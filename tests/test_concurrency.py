from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import pytest
from backend.app.services.ledger_service import ledger_service
from backend.app.services.query_service import select
from backend.app.services.audit_service import audit_service

def run_transfers(isolation="READ COMMITTED"):
    def transfer(i):
        return ledger_service.execute_transfer(1 if i%2==0 else 2,2 if i%2==0 else 1,"100.00",
            isolation_level=isolation,max_retries=10)
    with ThreadPoolExecutor(max_workers=4) as executor:
        results=list(executor.map(transfer,range(8)))
    assert all(r["status"]=="COMMITTED" for r in results)
    assert len(select("SELECT * FROM LEDGER_ENTRY"))==16
    assert sum(Decimal(r["balance"]) for r in select("SELECT balance FROM ACCOUNT"))==Decimal("300000")
    assert all(r["verdict"]=="MATCH" for r in ledger_service.reconcile_balances())

def test_concurrent_transfers_no_deadlock():
    run_transfers()

@pytest.mark.postgres
@pytest.mark.parametrize("isolation",["READ COMMITTED","REPEATABLE READ","SERIALIZABLE"])
def test_postgres_concurrent_audit_chain(isolation):
    run_transfers(isolation)
    assert audit_service.verify_hash_chain()["is_valid"]
