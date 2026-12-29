"""Read models shared by API routes; templates load these same API contracts."""
from datetime import datetime, timezone
from decimal import Decimal
from backend.app.repositories.db import db_manager
from backend.app.repositories.mongo_repo import mongo_repo

MONEY_FIELDS = {"balance","opening_balance","amount","requested_amount","cached_balance"}

def serialize(row):
    result = dict(row)
    for key, value in result.items():
        if value is not None and key in MONEY_FIELDS:
            result[key] = format(Decimal(str(value)), ".2f")
        elif isinstance(value, datetime):
            result[key] = value.astimezone(timezone.utc).isoformat()
        elif isinstance(value, Decimal):
            result[key] = str(value)
    return result

def select(query, params=()):
    with db_manager.get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            return [serialize(row) for row in cur.fetchall()]

def list_accounts():
    return select("""SELECT a.*,c.name AS customer_name FROM ACCOUNT a
        JOIN CUSTOMER c ON a.customer_id=c.customer_id ORDER BY a.account_id""")

def transactions(account_id=None, status=None, decision=None, date_from=None, date_to=None, limit=20, offset=0):
    clauses, params = [], []
    if account_id:
        clauses.append("""(t.source_account_id=%s OR t.destination_account_id=%s OR EXISTS
            (SELECT 1 FROM LEDGER_ENTRY l WHERE l.txn_id=t.txn_id AND l.account_id=%s))""")
        params.extend([account_id]*3)
    if status:
        clauses.append("t.status=%s")
        params.append(status)
    if decision:
        clauses.append("f.decision=%s")
        params.append(decision)
    if date_from:
        clauses.append("t.initiated_at >= %s")
        params.append(date_from.isoformat())
    if date_to:
        from datetime import timedelta
        clauses.append("t.initiated_at < %s")
        params.append((date_to+timedelta(days=1)).isoformat())
    query = """SELECT t.*,f.decision,f.risk_score,f.model_version
        FROM "transaction" t LEFT JOIN FRAUD_RESULT f ON t.txn_id=f.txn_id"""
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    rows = select(query+" ORDER BY t.txn_id DESC LIMIT %s OFFSET %s", (*params,limit,offset))
    for row in rows:
        row["amount"] = row["requested_amount"]
        if row["amount"] is None:
            legs = select("SELECT amount FROM LEDGER_ENTRY WHERE txn_id=%s AND direction='DEBIT'", (row["txn_id"],))
            row["amount"] = format(sum((Decimal(x["amount"]) for x in legs),Decimal(0)),".2f") if legs else None
    return rows

def alerts(status=None, severity=None, limit=50, offset=0):
    clauses, params = [], []
    if status:
        clauses.append("a.status=%s")
        params.append(status)
    if severity:
        clauses.append("a.severity=%s")
        params.append(severity)
    query = """SELECT a.*,f.txn_id,f.risk_score,f.decision,f.model_version,
        t.source_account_id,t.destination_account_id,t.requested_amount AS amount,t.status AS transaction_status
        FROM FRAUD_ALERT a JOIN FRAUD_RESULT f ON a.result_id=f.result_id
        JOIN "transaction" t ON t.txn_id=f.txn_id"""
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    rows = select(query+" ORDER BY a.alert_id DESC LIMIT %s OFFSET %s", (*params,limit,offset))
    evidence_unavailable = False
    for row in rows:
        row["evidence"], row["evidence_state"] = None, "UNAVAILABLE"
        if not evidence_unavailable:
            try:
                row["evidence"] = mongo_repo.get_alert_evidence(row["alert_id"])
                row["evidence_state"] = "AVAILABLE" if row["evidence"] else "PENDING"
            except Exception:
                # One unavailable dependency should not impose a timeout per row.
                evidence_unavailable = True
        row["reviews"] = select("""SELECT r.*,a.name AS analyst_name FROM ANALYST_REVIEW r
            JOIN ANALYST a ON r.analyst_id=a.analyst_id WHERE alert_id=%s ORDER BY review_id""", (row["alert_id"],))
    return rows
