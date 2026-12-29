import json
import time
from datetime import datetime,timezone
from backend.app.config import settings
from backend.app.repositories.db import db_manager
from backend.app.repositories.mongo_repo import mongo_repo,MongoRepository
from backend.app.repositories.redis_repo import redis_repo, RedisRepository
from backend.app.services.ledger_service import ledger_service
from backend.app.services.query_service import select
from backend.app.workers.outbox_worker import OutboxWorker, outbox_worker

def test_memory_mode_never_claims_durable_delivery():
    ledger_service.execute_transfer(1,2,"10.00")
    assert outbox_worker.process_pending_events()==0
    assert select("SELECT status FROM OUTBOX")[0]["status"]=="PENDING"

def test_redis_client_leaves_retries_to_outbox_schedule():
    client=RedisRepository().client
    retry=client.connection_pool.connection_kwargs["retry"]
    assert retry.get_retries()==0

def test_outbox_retry_after_simulated_nosql_failure(monkeypatch):
    ledger_service.execute_transfer(1,2,"10.00")
    monkeypatch.setattr(settings,"AUXILIARY_MODE","durable")
    def fail(*args):raise ConnectionError("unavailable")
    monkeypatch.setattr(outbox_worker,"_dispatch_event",fail)
    assert outbox_worker.process_pending_events()==0
    row=select("SELECT * FROM OUTBOX")[0]
    assert row["status"]=="PENDING" and row["attempts"]==1 and row["next_attempt_at"]
    assert outbox_worker.process_pending_events()==0
    with db_manager.get_connection() as conn:
        with conn.cursor() as cur:cur.execute("UPDATE OUTBOX SET next_attempt_at=NULL")
        conn.commit()
    monkeypatch.setattr(outbox_worker,"_dispatch_event",lambda *args:True)
    assert outbox_worker.process_pending_events()==1
    assert select("SELECT status FROM OUTBOX")[0]["status"]=="SENT"

def test_poison_event_does_not_block_batch(monkeypatch):
    ledger_service.execute_transfer(1,2,"10.00")
    ledger_service.execute_transfer(1,2,"20.00")
    with db_manager.get_connection() as conn:
        with conn.cursor() as cur:cur.execute("UPDATE OUTBOX SET payload='[]' WHERE outbox_id=1")
        conn.commit()
    monkeypatch.setattr(settings,"AUXILIARY_MODE","durable")
    monkeypatch.setattr(outbox_worker,"_dispatch_event",lambda *args:True)
    assert outbox_worker.process_pending_events()==1
    assert [r["status"] for r in select("SELECT status FROM OUTBOX ORDER BY outbox_id")]==["PENDING","SENT"]

def test_retry_exhaustion(monkeypatch):
    ledger_service.execute_transfer(1,2,"10.00")
    monkeypatch.setattr(settings,"AUXILIARY_MODE","durable")
    monkeypatch.setattr(outbox_worker,"max_attempts",1)
    def fail(*args):raise ConnectionError()
    monkeypatch.setattr(outbox_worker,"_dispatch_event",fail)
    outbox_worker.process_pending_events()
    assert select("SELECT status FROM OUTBOX")[0]["status"]=="FAILED"

def test_redelivery_after_worker_restart_is_idempotent(monkeypatch):
    ledger_service.execute_transfer(1,2,"10.00")
    monkeypatch.setattr(settings,"AUXILIARY_MODE","durable")
    velocity_txns=set()
    fraud_txns=set()
    raw_events=set()
    monkeypatch.setattr(redis_repo,"increment_velocity",
        lambda source,window,txn_id,occurred: velocity_txns.add(txn_id) or len(velocity_txns))
    monkeypatch.setattr(redis_repo,"add_recent_device",lambda *args:True)
    monkeypatch.setattr(redis_repo,"add_recent_merchant",lambda *args:True)
    monkeypatch.setattr(mongo_repo,"upsert_alert_evidence",lambda *args:None)
    monkeypatch.setattr(mongo_repo,"upsert_fraud_evidence",lambda txn_id,*args:fraud_txns.add(txn_id))
    monkeypatch.setattr(mongo_repo,"insert_raw_event",lambda outbox_id,*args:raw_events.add(outbox_id))

    crashed_worker=OutboxWorker()
    dispatch=crashed_worker._dispatch_event
    def crash_after_delivery(*args):
        dispatch(*args)
        raise ConnectionError("worker stopped before SQL acknowledgement")
    monkeypatch.setattr(crashed_worker,"_dispatch_event",crash_after_delivery)
    assert crashed_worker.process_pending_events()==0
    pending=select("SELECT status,attempts FROM OUTBOX")[0]
    assert pending["status"]=="PENDING" and pending["attempts"]==1
    with db_manager.get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE OUTBOX SET next_attempt_at=NULL")
        conn.commit()

    restarted_worker=OutboxWorker()
    assert restarted_worker.process_pending_events()==1
    assert select("SELECT status FROM OUTBOX")[0]["status"]=="SENT"
    assert len(velocity_txns)==len(fraud_txns)==len(raw_events)==1

def test_velocity_redelivery_and_old_events():
    now=time.time()
    assert redis_repo.increment_velocity(1,3600,1,now)==1
    assert redis_repo.increment_velocity(1,3600,1,now)==1
    assert redis_repo.increment_velocity(1,3600,2,now-4000)==1
    assert redis_repo.increment_velocity(1,3600,3,now)==2
    assert redis_repo.increment_velocity(1,3600,4,now+4000)==2

def test_evidence_documents_are_independent():
    payload={"features":{"amount":10}}
    mongo_repo.upsert_alert_evidence(1,payload)
    mongo_repo.upsert_fraud_evidence(2,payload)
    payload["features"]["amount"]=100
    assert "_id" not in payload
    assert mongo_repo.get_alert_evidence(1)["_id"]==1
    assert mongo_repo.get_fraud_evidence(2)["_id"]=="txn_2"
    assert mongo_repo.get_alert_evidence(1)["features"]["amount"]==10

def test_mongo_write_errors_propagate(monkeypatch):
    monkeypatch.setattr(settings,"AUXILIARY_MODE","durable")
    class Failure:
        def __getitem__(self,key):return self
        def replace_one(self,*args,**kwargs):raise ConnectionError("down")
    repo=MongoRepository();repo._client=Failure()
    import pytest
    with pytest.raises(ConnectionError):repo.upsert_fraud_evidence(1,{})
    assert not repo._memory_evidence
