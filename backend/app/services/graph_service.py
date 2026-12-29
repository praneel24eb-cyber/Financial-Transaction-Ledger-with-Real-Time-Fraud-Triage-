"""Read-only transfer graph. Amounts stay decimal until the response boundary."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from backend.app.repositories.db import db_manager

LIMIT = 1000
DEPTH = 3


def _time(value):
    stamp = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    return stamp.astimezone(timezone.utc) if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _read(filters):
    clauses = ["txn_type='TRANSFER'", "status IN ('COMMITTED','ROLLED_BACK')"
               if filters.declined else "status='COMMITTED'"]
    params = []
    if filters.date_from:
        clauses.append("initiated_at >= %s")
        params.append(filters.date_from.isoformat())
    if filters.date_to:
        clauses.append("initiated_at < %s")
        params.append((filters.date_to + timedelta(days=1)).isoformat())
    if filters.through:
        clauses.append("txn_id <= %s")
        params.append(filters.through)
    # t.* lets old SQLite files omit the three optional transfer fields.
    # Only a single balanced pair can supply missing endpoints.
    sql = f"""
        WITH recent AS (
            SELECT * FROM "transaction" WHERE {' AND '.join(clauses)}
            ORDER BY initiated_at DESC, txn_id DESC LIMIT %s
        ), pairs AS (
            SELECT l.txn_id,
                MAX(CASE WHEN direction='DEBIT' THEN account_id END) AS debit_id,
                MAX(CASE WHEN direction='CREDIT' THEN account_id END) AS credit_id,
                MAX(CASE WHEN direction='DEBIT' THEN amount END) AS debit_amount,
                MAX(CASE WHEN direction='CREDIT' THEN amount END) AS credit_amount
            FROM LEDGER_ENTRY l JOIN recent r ON r.txn_id=l.txn_id
            GROUP BY l.txn_id HAVING COUNT(*)=2
        )
        SELECT t.*, f.risk_score, f.decision, p.debit_id, p.credit_id,
               p.debit_amount, p.credit_amount
        FROM recent t LEFT JOIN FRAUD_RESULT f ON f.txn_id=t.txn_id
        LEFT JOIN pairs p ON p.txn_id=t.txn_id
        ORDER BY t.initiated_at DESC, t.txn_id DESC
    """
    with db_manager.get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, (*params, LIMIT + 1))
        rows = cur.fetchall()
        ids = {r.get(key) for r in rows for key in
               ('source_account_id', 'destination_account_id', 'debit_id', 'credit_id')}
        ids.discard(None)
        accounts = {}
        # Keep parameter counts within older SQLite limits too.
        ids = sorted(ids)
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            marks = ','.join(['%s'] * len(chunk))
            cur.execute(f"SELECT account_id,status FROM ACCOUNT WHERE account_id IN ({marks})", chunk)
            accounts.update({str(a['account_id']): a['status'] for a in cur.fetchall()})
    return rows, accounts


def _example():
    """Separate illustrative records, never persisted or merged into the ledger."""
    accounts = {str(i): 'ACTIVE' for i in range(101, 113)}
    accounts['111'] = 'FROZEN'
    start = datetime(2026, 1, 15, 8, tzinfo=timezone.utc)
    transfers = [
        (101, 102, 4500, 18), (102, 103, 4200, 61), (103, 101, 4000, 70),
        (104, 102, 600, 14), (105, 102, 750, 27), (106, 102, 900, 29),
        (102, 107, 1200, 58), (107, 108, 825, 32), (107, 109, 540, 40),
        (107, 110, 370, 52), (110, 112, 230, 21), (101, 102, 80, 19),
        (112, 111, 500, 12), (111, 101, 9000, 94),
    ]
    rows = []
    for i, (src, dst, amount, risk) in enumerate(transfers, 1):
        rows.append(dict(txn_id=i, initiated_at=start + timedelta(minutes=3*i),
                         source_account_id=src, destination_account_id=dst, requested_amount=amount,
                         risk_score=risk, status='ROLLED_BACK' if risk > 80 else 'COMMITTED',
                         decision='ROLLBACK' if risk > 80 else 'REVIEW' if risk >= 50 else 'APPROVE'))
    return rows[::-1], accounts


def _transfer(row, accounts):
    src, dst = row.get('source_account_id'), row.get('destination_account_id')
    amount = row.get('requested_amount')
    if None in (src, dst, amount):
        if (row['status'] != 'COMMITTED' or not row.get('debit_id') or not row.get('credit_id')
                or Decimal(str(row['debit_amount'])) != Decimal(str(row['credit_amount']))
                or src not in (None, row['debit_id']) or dst not in (None, row['credit_id'])):
            return None
        src, dst, amount = row['debit_id'], row['credit_id'], row['debit_amount']
    if src == dst or str(src) not in accounts or str(dst) not in accounts:
        return None
    return dict(id=str(row['txn_id']), source=str(src), target=str(dst),
                amount=format(Decimal(str(amount)), '.2f'), time=_time(row['initiated_at']).isoformat(),
                risk=row['risk_score'], decision=row['decision'], status=row['status'])


def network(filters):
    rows, accounts = _example() if filters.example else _read(filters)
    if filters.example:
        rows = [r for r in rows if (filters.declined or r['status'] == 'COMMITTED')
                and (not filters.date_from or r['initiated_at'].date() >= filters.date_from)
                and (not filters.date_to or r['initiated_at'].date() <= filters.date_to)]
    nodes, groups = {}, defaultdict(list)
    skipped = 0
    for row in rows[:LIMIT]:
        tx = _transfer(row, accounts)
        if not tx:
            skipped += 1
            continue
        if filters.decision and tx['decision'] != filters.decision:
            continue
        amount = Decimal(tx['amount'])
        if amount < filters.minimum or (filters.maximum is not None and amount > filters.maximum):
            continue
        src, dst = tx['source'], tx['target']
        groups[src, dst, tx['status']].append(tx)
        for key in (src, dst):
            item = nodes.setdefault(key, dict(id=key, status=accounts[key], risk=None,
                                               count=0, incoming=Decimal(0), outgoing=Decimal(0)))
            item['count'] += 1
            if key == src and tx['risk'] is not None:
                item['risk'] = max(item['risk'] or 0, tx['risk'])
            if tx['status'] == 'COMMITTED':
                item['outgoing' if key == src else 'incoming'] += amount

    edges = []
    for (src, dst, status), items in groups.items():
        total = sum(Decimal(t['amount']) for t in items) if status == 'COMMITTED' else 0
        edges.append(dict(id=f"{src}-{dst}-{status}", source=src, target=dst, status=status,
                          total=format(total, '.2f'), count=len(items), transactions=items))
    for item in nodes.values():
        for field in ('incoming', 'outgoing'):
            item[field] = format(item[field], '.2f')
    return dict(nodes=list(nodes.values()), edges=edges, skipped=skipped,
                through=max((r['txn_id'] for r in rows[:LIMIT]), default=0),
                truncated=len(rows) > LIMIT, limit=LIMIT, example=filters.example)


def _posted(graph):
    return sorted((tx for e in graph['edges'] if e['status'] == 'COMMITTED'
                   for tx in e['transactions']), key=lambda t: (t['time'], int(t['id'])))


def _paths(start, posted):
    """Keep the earliest arrival for each node and depth. Ties cannot imply order."""
    levels = [{start: []}] + [{} for _ in range(DEPTH)]
    for tx in posted:
        src, dst = tx['source'], tx['target']
        for depth in range(1, DEPTH + 1):
            prior = levels[depth-1].get(src)
            if prior is None or dst in levels[depth]:
                continue
            if prior and prior[-1]['time'] >= tx['time']:
                continue
            levels[depth][dst] = prior + [tx]
    return levels[1:]


def trace(graph, start):
    found = {}
    for level in _paths(start, _posted(graph)):
        for target, path in level.items():
            if target != start and target not in found:
                found[target] = [tx['id'] for tx in path]
    return dict(depth=DEPTH, paths=found)


def patterns(graph):
    posted = _posted(graph)
    incoming, outgoing = defaultdict(dict), defaultdict(dict)
    last_received, rapid = {}, {}
    for tx in posted:
        src, dst = tx['source'], tx['target']
        incoming[dst][src] = outgoing[src][dst] = tx['id']
        previous = last_received.get(src)
        if previous:
            gap = _time(tx['time']) - _time(previous['time'])
            if timedelta(0) < gap <= timedelta(minutes=10):
                rapid[src] = [previous['id'], tx['id']]
        last_received[dst] = tx
    results = []
    for kind, groups in [('Fan-in', incoming), ('Fan-out', outgoing)]:
        for account, neighbors in groups.items():
            if len(neighbors) >= 3:
                results.append(dict(kind=kind, account=account, ids=list(neighbors.values())))
    for account, ids in rapid.items():
        results.append(dict(kind='Rapid onward transfer', account=account, ids=ids))

    # A return to the origin within 2–3 strictly ordered transfers forms a short cycle.
    for account in incoming.keys() & outgoing.keys():
        for level in _paths(account, posted):
            if account in level:
                results.append(dict(kind='Circular transfer', account=account,
                                    ids=[tx['id'] for tx in level[account]]))
                break
    return sorted(results, key=lambda item: (item['kind'], item['account']))
