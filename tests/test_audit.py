import pytest
from backend.app.repositories.db import db_manager
from backend.app.services.audit_service import audit_service
from backend.app.services.ledger_service import ledger_service

def test_local_audit_unavailable(client):
    assert client.get("/api/v1/audit/verify/chain",headers={"X-User-Role":"admin"}).status_code==501

@pytest.mark.postgres
def test_audit_hash_chain_valid():
    ledger_service.execute_transfer(1,2,"500.00")
    result=audit_service.verify_hash_chain()
    assert result["is_valid"] and result["total_rows"]>0

@pytest.mark.postgres
def test_audit_hash_chain_tamper_detection():
    with db_manager.get_connection() as conn:
        with conn.cursor() as cur:cur.execute("UPDATE AUDIT_LOG SET row_hash=repeat('b',64) WHERE audit_id=(SELECT max(audit_id) FROM AUDIT_LOG)")
        conn.commit()
    assert not audit_service.verify_hash_chain()["is_valid"]

@pytest.mark.postgres
def test_database_rejects_unbalanced_legs():
    with pytest.raises(Exception):
        with db_manager.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO TRANSACTION(txn_type,status) VALUES ('TRANSFER','COMMITTED') RETURNING txn_id""")
                txn=cur.fetchone()["txn_id"]
                cur.execute("INSERT INTO LEDGER_ENTRY(account_id,txn_id,direction,amount) VALUES (1,%s,'DEBIT',10)",(txn,))
            conn.commit()
