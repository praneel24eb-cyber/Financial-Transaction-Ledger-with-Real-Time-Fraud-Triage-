from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor
import pytest
from backend.app.services.query_service import select
from backend.app.services.ledger_service import ledger_service
from backend.app.repositories.db import db_manager
from backend.app.fraud.infer import fraud_engine

def test_successful_transfer(post_transfer,client):
    response=post_transfer("500.01")
    assert response.status_code==201,response.text
    data=response.json()
    assert data["status"]=="COMMITTED"
    assert data["source_balance"]=="99499.99"
    assert data["destination_balance"]=="100500.01"
    assert data["model_version"]=="test-model"
    detail=client.get("/api/v1/transactions/"+str(data["txn_id"])).json()
    assert detail["transaction"]["status"]=="COMMITTED"
    assert [e["direction"] for e in detail["ledger_entries"]]==["DEBIT","CREDIT"]
    assert {e["amount"] for e in detail["ledger_entries"]}=={"500.01"}
    assert all(r["verdict"]=="MATCH" for r in ledger_service.reconcile_balances())

@pytest.mark.parametrize("amount",["0","-1","0.001","NaN","Infinity","1000000000000.00"])
def test_invalid_amounts(post_transfer,amount):
    assert post_transfer(amount).status_code==422
    assert not select('SELECT * FROM "transaction"')

def test_insufficient_balance(post_transfer):
    assert post_transfer("100000.01").status_code==402
    assert not select("SELECT * FROM OUTBOX")

def test_invalid_account(post_transfer):
    assert post_transfer(source_account_id=9999).status_code==404

def test_self_transfer_rejected(post_transfer):
    assert post_transfer(destination_account_id=1).status_code==400

def test_wrong_device_and_merchant(post_transfer):
    assert post_transfer(device_id=2).status_code==422
    assert post_transfer(merchant_id=999).status_code==422

def test_review_and_rollback(post_transfer,monkeypatch,client):
    monkeypatch.setattr(fraud_engine,"score_transaction",lambda f:(65,"REVIEW","test"))
    review=post_transfer("250.00").json()
    assert review["status"]=="COMMITTED" and review["decision"]=="REVIEW"
    monkeypatch.setattr(fraud_engine,"score_transaction",lambda f:(90,"ROLLBACK","test"))
    declined=post_transfer("75000.00").json()
    assert declined["status"]=="ROLLED_BACK"
    assert declined["source_balance"]=="99750.00"
    detail=client.get("/api/v1/transactions/"+str(declined["txn_id"])).json()
    assert detail["ledger_entries"]==[]
    assert client.get("/api/v1/accounts/1").json()["status"]=="FROZEN"
    attempts=client.get("/api/v1/transactions").json()
    assert attempts[0]["amount"]=="75000.00"
    assert len(select("SELECT * FROM FRAUD_ALERT"))==2

def test_idempotency_replay_and_conflict(client):
    payload=dict(source_account_id=1,destination_account_id=2,amount="10.00",device_id=1)
    headers={"Idempotency-Key":"test-replay-001"}
    first=client.post("/api/v1/transactions",json=payload,headers=headers)
    replay=client.post("/api/v1/transactions",json=payload,headers=headers)
    assert first.status_code==replay.status_code==201
    assert first.json()==replay.json()
    assert len(select('SELECT * FROM "transaction"'))==1
    payload["amount"]="11.00"
    assert client.post("/api/v1/transactions",json=payload,headers=headers).status_code==409

def test_transfer_requires_idempotency_key(client):
    payload=dict(source_account_id=1,destination_account_id=2,amount="10.00",device_id=1)
    assert client.post("/api/v1/transactions",json=payload).status_code==422
    assert not select('SELECT * FROM "transaction"')

def test_concurrent_duplicate_has_one_effect():
    def transfer():
        return ledger_service.execute_transfer(1,2,"0.01",request_key="concurrent-key")
    with ThreadPoolExecutor(max_workers=4) as executor:
        results=list(executor.map(lambda _:transfer(),range(4)))
    assert len({r["txn_id"] for r in results})==1
    assert select("SELECT balance FROM ACCOUNT WHERE account_id=1")[0]["balance"]=="99999.99"

def test_account_balance_reconciliation():
    with db_manager.get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE ACCOUNT SET balance='99999.00' WHERE account_id=1")
            cur.execute("UPDATE ACCOUNT SET opening_balance=NULL WHERE account_id=2")
        conn.commit()
    results=ledger_service.reconcile_balances()
    assert results[0]["discrepancy"]=="-1.00"
    assert results[0]["verdict"]=="MISMATCH"
    assert results[1]["verdict"]=="UNKNOWN_OPENING_BALANCE"

def test_history_filters(post_transfer,client):
    post_transfer()
    assert len(client.get("/api/v1/transactions?account_id=1&status=COMMITTED").json())==1
    assert client.get("/api/v1/transactions?account_id=3").json()==[]
    assert client.get("/api/v1/transactions?date_from=2026-11-22&date_to=2026-11-21").status_code==422

def test_sqlite_isolation_is_explicit(post_transfer):
    assert post_transfer(isolation_level="SERIALIZABLE").status_code==400

def test_failure_rolls_back_all_writes(monkeypatch):
    from backend.app.repositories.db import SQLiteCursor
    original=SQLiteCursor.execute
    def injected(self,query,params=None):
        if "INSERT INTO OUTBOX" in query:
            raise RuntimeError("injected failure")
        return original(self,query,params)
    monkeypatch.setattr(SQLiteCursor,"execute",injected)
    with pytest.raises(Exception):
        ledger_service.execute_transfer(1,2,"100.00")
    assert not select('SELECT * FROM "transaction"')
    assert not select("SELECT * FROM LEDGER_ENTRY")
    assert Decimal(select("SELECT balance FROM ACCOUNT WHERE account_id=1")[0]["balance"])==Decimal("100000")
