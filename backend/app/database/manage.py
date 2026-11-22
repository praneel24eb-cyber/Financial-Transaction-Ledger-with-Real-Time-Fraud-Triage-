"""Explicit database setup. Back up existing data before running migrations."""
import argparse
from backend.app.repositories.db import db_manager
from backend.app.database.seed import seed_database

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["init","seed","inspect"])
    args=parser.parse_args()
    if args.action == "init":
        db_manager.init_db()
        print("Additive schema setup complete. Historical data was not reconciled or rewritten.")
    elif args.action == "seed":
        seed_database()
        print("Synthetic fixtures created.")
    else:
        from backend.app.services.query_service import select
        from backend.app.services.ledger_service import ledger_service
        import json
        print(json.dumps({"reconciliation":ledger_service.reconcile_balances(),
            "pending_transactions":select('SELECT txn_id,status FROM "transaction" WHERE status=\'PENDING\'')},indent=2))

if __name__ == "__main__":
    main()