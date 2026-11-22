"""All tests use disposable databases and a temporary model; never the user's ledger."""
import os
import tempfile
import uuid
from pathlib import Path
import pytest

os.environ["TESTING"]="true"
os.environ["START_WORKER"]="false"
os.environ["DATABASE_MODE"]="sqlite"
os.environ["AUXILIARY_MODE"]="memory"
os.environ["DEBUG"]="false"
_import_artifacts = tempfile.TemporaryDirectory(prefix="ledgerguard-test-import-")
os.environ["MODEL_PATH"]=str(Path(_import_artifacts.name)/"missing-model.joblib")

from backend.app.config import settings
from backend.app.repositories.db import db_manager
from backend.app.repositories.redis_repo import redis_repo
from backend.app.repositories.mongo_repo import mongo_repo
from backend.app.fraud.infer import fraud_engine
from backend.app.services.ledger_service import utcnow

@pytest.fixture(autouse=True)
def isolated_database(tmp_path,monkeypatch,request):
    postgres=request.node.get_closest_marker("postgres") is not None
    if postgres:
        name=os.getenv("TEST_POSTGRES_DB","")
        if not name:
            pytest.skip("Set TEST_POSTGRES_DB ending in _test to run PostgreSQL integration checks.")
        if not name.endswith("_test"):
            pytest.fail("Refusing to reset a database whose name does not end in _test.")
        if os.getenv("TEST_POSTGRES_ALLOW_RESET") != "YES":
            pytest.fail("PostgreSQL fixtures drop the public schema. Set TEST_POSTGRES_ALLOW_RESET=YES only after confirming this is a disposable database.")
        monkeypatch.setattr(settings,"DATABASE_MODE","postgres")
        monkeypatch.setattr(settings,"POSTGRES_DB",name)
        monkeypatch.setattr(settings,"POSTGRES_HOST",os.getenv("TEST_POSTGRES_HOST","localhost"))
        monkeypatch.setattr(settings,"POSTGRES_PORT",int(os.getenv("TEST_POSTGRES_PORT","5432")))
        monkeypatch.setattr(settings,"POSTGRES_USER",os.getenv("TEST_POSTGRES_USER","postgres"))
        monkeypatch.setattr(settings,"POSTGRES_PASSWORD",os.getenv("TEST_POSTGRES_PASSWORD",""))
        with db_manager.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DROP SCHEMA public CASCADE")
                cur.execute("CREATE SCHEMA public")
            conn.commit()
    else:
        monkeypatch.setattr(settings,"DATABASE_MODE","sqlite")
        monkeypatch.setattr(settings,"SQLITE_PATH",str(tmp_path/"ledger_test.db"))
    monkeypatch.setattr(settings,"MODEL_PATH",str(tmp_path/"test_model.joblib"))
    monkeypatch.setattr(settings,"AUXILIARY_MODE","memory")
    monkeypatch.setattr(settings,"TESTING",True)
    monkeypatch.setattr(settings,"START_WORKER",False)
    monkeypatch.setattr(fraud_engine,"model_meta",None)
    monkeypatch.setattr(fraud_engine,"score_transaction",lambda features:(10,"APPROVE","test-model"))
    db_manager.init_db()
    now=utcnow()
    with db_manager.get_connection() as conn:
        with conn.cursor() as cur:
            db_manager.begin_write(cur)
            for i in range(1,4):
                cur.execute("INSERT INTO CUSTOMER(name,email,kyc_status,created_at) VALUES (%s,%s,'VERIFIED',%s)",(f"Test {i}",f"test{i}@example.test",now))
                cur.execute("INSERT INTO ACCOUNT(customer_id,account_type,balance,opening_balance,status,created_at) VALUES (%s,'SAVINGS','100000.00','100000.00','ACTIVE',%s)",(i,now))
                cur.execute("INSERT INTO DEVICE(customer_id,fingerprint,first_seen) VALUES (%s,%s,%s)",(i,f"test-device-{i}",now))
            cur.execute("INSERT INTO ANALYST(name,role) VALUES ('Test Analyst','Analyst')")
            cur.execute("INSERT INTO MERCHANT(name,country,created_at) VALUES ('Store','IN',%s)",(now,))
        conn.commit()
    redis_repo._memory_counters.clear()
    redis_repo._memory_sets.clear()
    mongo_repo._memory_evidence.clear()
    mongo_repo._memory_events.clear()
    yield

@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from backend.app.main import app
    # Avoid startup model reload and background workers; use the initialized fixture.
    test_client = TestClient(app,raise_server_exceptions=False)
    yield test_client
    test_client.close()

@pytest.fixture
def post_transfer(client):
    def send(amount="500.00",**fields):
        payload=dict(source_account_id=1,destination_account_id=2,amount=amount,device_id=1)
        payload.update(fields)
        return client.post("/api/v1/transactions",json=payload,
            headers={"Idempotency-Key":"test-"+uuid.uuid4().hex})
    return send
