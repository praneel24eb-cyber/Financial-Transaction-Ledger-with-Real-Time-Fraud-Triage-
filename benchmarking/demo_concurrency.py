"""Measured opposite-direction transfers, restricted to disposable PostgreSQL data."""
import argparse
import json
import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

# Preserve invocation from arbitrary working directories.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.config import settings
from backend.app.repositories.db import db_manager
from backend.app.services.ledger_service import ledger_service
from backend.app.services.audit_service import audit_service

logger = logging.getLogger("ConcurrencyDemo")


def run_concurrent_transfer_demo(confirm_disposable=False, isolation="READ COMMITTED"):
    if not confirm_disposable:
        raise ValueError("Pass --confirm-disposable; this demonstration posts real transfers.")
    if not db_manager.use_postgres or not settings.POSTGRES_DB.endswith(("_test", "_demo")):
        raise ValueError("Use PostgreSQL and a disposable database named with _test or _demo suffix.")

    with db_manager.get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT account_id, balance FROM ACCOUNT WHERE status='ACTIVE' ORDER BY account_id LIMIT 2")
            accounts = cur.fetchall()
            if len(accounts) != 2 or any(Decimal(str(row["balance"])) < Decimal("500") for row in accounts):
                raise ValueError("Two active accounts with at least INR 500 each are required.")
            ids = [row["account_id"] for row in accounts]
            before_total = sum(Decimal(str(row["balance"])) for row in accounts)
            cur.execute("SELECT COUNT(*) AS count FROM LEDGER_ENTRY")
            before_entries = cur.fetchone()["count"]
            devices = {}
            for account_id in ids:
                cur.execute("""SELECT d.device_id FROM DEVICE d JOIN ACCOUNT a
                    ON a.customer_id=d.customer_id WHERE a.account_id=%s ORDER BY d.device_id LIMIT 1""",
                    (account_id,))
                row = cur.fetchone()
                devices[account_id] = row["device_id"] if row else None

    def transfer(pair):
        source, destination = pair
        return ledger_service.execute_transfer(source, destination, "500.00",
            device_id=devices[source], isolation_level=isolation, max_retries=5)

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(transfer, [ids, list(reversed(ids))]))
    elapsed = time.perf_counter() - started

    with db_manager.get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT balance FROM ACCOUNT WHERE account_id IN (%s,%s)", tuple(ids))
            after_total = sum(Decimal(str(row["balance"])) for row in cur.fetchall())
            cur.execute("SELECT COUNT(*) AS count FROM LEDGER_ENTRY")
            added_entries = cur.fetchone()["count"] - before_entries

    committed = all(row["status"] == "COMMITTED" for row in results)
    conserved = after_total == before_total
    balanced = all(row["verdict"] == "MATCH" for account_id in ids
        for row in ledger_service.reconcile_balances(account_id))
    audit = audit_service.verify_hash_chain()
    passed = committed and conserved and added_entries == 4 and balanced and audit["is_valid"]
    report = {
        "database_mode": "postgres",
        "isolation": isolation,
        "concurrent_requests": 2,
        "elapsed_ms": round(elapsed * 1000, 3),
        "transaction_ids": [row["txn_id"] for row in results],
        "outcomes": [row["status"] for row in results],
        "balance_before": format(before_total, ".2f"),
        "balance_after": format(after_total, ".2f"),
        "ledger_entries_added": added_entries,
        "reconciliation_matches": balanced,
        "audit_valid": audit["is_valid"],
        "passed": passed,
        "scope": "Two transfers on disposable data; not a throughput benchmark or proof of deadlock freedom.",
    }
    print(json.dumps(report, indent=2))
    if not passed:
        raise RuntimeError("Concurrency demonstration did not meet all accounting and audit checks.")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-disposable", action="store_true")
    parser.add_argument("--isolation", choices=["READ COMMITTED", "REPEATABLE READ", "SERIALIZABLE"],
                        default="READ COMMITTED")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    run_concurrent_transfer_demo(args.confirm_disposable, args.isolation)
