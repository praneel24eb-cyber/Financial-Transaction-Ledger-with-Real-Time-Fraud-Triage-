"""Migration checks run only on newly created temporary legacy databases."""
import sqlite3
from decimal import Decimal
import pytest
from backend.app.config import settings
from backend.app.repositories.db import db_manager
from backend.app.services.ledger_service import ledger_service
from backend.app.services.query_service import select, transactions
from backend.app.database.seed import seed_database


def test_legacy_sqlite_migration_preserves_financial_and_audit_data(tmp_path, monkeypatch):
    path = tmp_path / "legacy_copy.db"
    with sqlite3.connect(path) as conn:
        conn.executescript('''
            CREATE TABLE CUSTOMER(customer_id INTEGER PRIMARY KEY, name TEXT, email TEXT,
                kyc_status TEXT, created_at TEXT);
            CREATE TABLE ACCOUNT(account_id INTEGER PRIMARY KEY, customer_id INTEGER,
                account_type TEXT, balance REAL, status TEXT, created_at TEXT);
            CREATE TABLE "TRANSACTION"(txn_id INTEGER PRIMARY KEY, device_id INTEGER,
                merchant_id INTEGER, txn_type TEXT, status TEXT, initiated_at TEXT);
            CREATE TABLE LEDGER_ENTRY(entry_id INTEGER PRIMARY KEY, account_id INTEGER,
                txn_id INTEGER, direction TEXT, amount REAL, created_at TEXT);
            CREATE TABLE AUDIT_LOG(log_id INTEGER PRIMARY KEY, table_name TEXT, operation TEXT,
                old_data TEXT, new_data TEXT, prev_hash TEXT, row_hash TEXT, created_at TEXT);
            INSERT INTO CUSTOMER VALUES (1,'Legacy customer','legacy@example.test','VERIFIED','2026-01-01');
            INSERT INTO ACCOUNT VALUES (1,1,'SAVINGS',1234.56,'ACTIVE','2026-01-01');
            INSERT INTO "TRANSACTION" VALUES (1,NULL,NULL,'TRANSFER','PENDING','2026-01-01');
            INSERT INTO "TRANSACTION" VALUES (2,NULL,NULL,'TRANSFER','ROLLED_BACK','2026-01-02');
            INSERT INTO LEDGER_ENTRY VALUES (1,1,1,'DEBIT',12.34,'2026-01-01');
            INSERT INTO AUDIT_LOG VALUES (1,'account','INSERT',NULL,'{"balance":1234.56}',
                'legacy-previous','legacy-hash','2026-01-01');
        ''')
        old_audit = conn.execute("SELECT * FROM AUDIT_LOG").fetchall()
    monkeypatch.setattr(settings, "SQLITE_PATH", str(path))

    db_manager.init_db()
    db_manager.init_db()  # Repeatable, without changing historical interpretation.

    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT * FROM AUDIT_LOG").fetchall() == old_audit
        assert conn.execute('SELECT status FROM "TRANSACTION" ORDER BY txn_id').fetchall() == [
            ("PENDING",), ("ROLLED_BACK",)]
        assert conn.execute("SELECT balance,opening_balance FROM ACCOUNT").fetchone() == (1234.56, None)
        assert conn.execute("SELECT COUNT(*) FROM LEDGER_ENTRY").fetchone()[0] == 1
    reconciliation = ledger_service.reconcile_balances()[0]
    assert reconciliation["verdict"] == "UNKNOWN_OPENING_BALANCE"
    assert reconciliation["expected_balance"] is None
    rows = transactions()
    assert rows[0]["amount"] is None  # Declined legacy amount must not be invented.
    assert rows[1]["amount"] == "12.34"  # Posted amount remains recoverable.


def test_seed_refuses_existing_database_without_writes():
    before = select("SELECT * FROM ACCOUNT")
    with pytest.raises(ValueError, match="empty database"):
        seed_database()
    assert select("SELECT * FROM ACCOUNT") == before
    assert not select('SELECT * FROM "TRANSACTION"')


def test_seed_creates_consistent_opening_balances_and_real_transfer(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "SQLITE_PATH", str(tmp_path / "new_demo.db"))
    db_manager.init_db()
    seed_database(num_customers=3, num_accounts=3)
    rows = ledger_service.reconcile_balances()
    assert len(rows) == 3
    assert all(row["verdict"] == "MATCH" for row in rows)
    assert sum(Decimal(row["cached_balance"]) for row in rows) == Decimal("300000")
    assert len(select('SELECT * FROM "TRANSACTION"')) == 1
    assert len(select("SELECT * FROM LEDGER_ENTRY")) == 2
    assert len(select("SELECT * FROM OUTBOX")) == 1


def test_new_account_opening_balance_reconciles(client):
    response = client.post("/api/v1/accounts", json={
        "customer_id": 1, "account_type": "WALLET", "initial_balance": "12.34"},
        headers={"X-User-Role":"admin"})
    assert response.status_code == 201, response.text
    result = ledger_service.reconcile_balances(response.json()["account_id"])[0]
    assert result["cached_balance"] == result["expected_balance"] == "12.34"
    assert result["net_ledger_movement"] == "0.00"
    assert result["verdict"] == "MATCH"
