"""At-least-once delivery; SENT requires both durable destinations."""
import json
import logging
from datetime import datetime, timedelta, timezone
from threading import Event
from backend.app.config import settings
from backend.app.repositories.db import db_manager
from backend.app.repositories.redis_repo import redis_repo
from backend.app.repositories.mongo_repo import mongo_repo

logger=logging.getLogger(__name__)

class OutboxWorker:
    def __init__(self,max_attempts=5):
        self.max_attempts=max_attempts

    def process_pending_events(self, stop_event=None):
        if settings.AUXILIARY_MODE != "durable":
            # Memory demonstrations are never acknowledged as durable delivery.
            return 0
        processed=0
        for _ in range(20):
            if stop_event is not None and stop_event.is_set():
                break
            now=datetime.now(timezone.utc)
            with db_manager.get_connection() as conn:
                with conn.cursor() as cur:
                    db_manager.begin_write(cur)
                    query="""SELECT * FROM OUTBOX WHERE status='PENDING' AND attempts < %s
                        AND (next_attempt_at IS NULL OR next_attempt_at <= %s)
                        ORDER BY outbox_id LIMIT 1"""
                    if db_manager.use_postgres:
                        query+=" FOR UPDATE SKIP LOCKED"
                    cur.execute(query,(self.max_attempts,now.isoformat()))
                    row=cur.fetchone()
                    if not row:
                        break
                    try:
                        payload=json.loads(row["payload"]) if isinstance(row["payload"],str) else row["payload"]
                        if not isinstance(payload,dict):
                            raise ValueError("Invalid event payload")
                        if not payload.get("occurred_at"):
                            created = row["created_at"]
                            payload["occurred_at"] = created.isoformat() if isinstance(created, datetime) else created
                        self._dispatch_event(row["outbox_id"],row["txn_id"],row["event_type"],payload)
                        cur.execute("UPDATE OUTBOX SET status='SENT',last_error=NULL WHERE outbox_id=%s",(row["outbox_id"],))
                        processed+=1
                    except Exception as error:
                        logger.warning("Outbox event %s failed: %s",row["outbox_id"],type(error).__name__)
                        attempts=row["attempts"]+1
                        next_at=now+timedelta(seconds=min(300,2**attempts))
                        cur.execute("""UPDATE OUTBOX SET status=%s,attempts=%s,next_attempt_at=%s,last_error=%s
                            WHERE outbox_id=%s""",("FAILED" if attempts>=self.max_attempts else "PENDING",
                            attempts,next_at.isoformat(),type(error).__name__,row["outbox_id"]))
                    conn.commit()
        return processed

    def _dispatch_event(self,outbox_id,txn_id,event_type,payload):
        source=payload["source_account_id"]
        event_time=datetime.fromisoformat(payload["occurred_at"].replace("Z","+00:00"))
        if event_time.tzinfo is None:
            event_time=event_time.replace(tzinfo=timezone.utc)
        occurred=event_time.timestamp()
        redis_repo.increment_velocity(source,3600,txn_id,occurred)
        if payload.get("device_id"):
            redis_repo.add_recent_device(source,payload["device_id"])
        if payload.get("merchant_id"):
            redis_repo.add_recent_merchant(source,payload["merchant_id"])
        evidence={**payload,"outbox_id":outbox_id,"event_type":event_type,
            "processed_at":datetime.now(timezone.utc).isoformat(),
            "explanation":f"Risk {payload.get('risk_score')}/100; decision {payload.get('decision')}"}
        if payload.get("alert_id"):
            mongo_repo.upsert_alert_evidence(payload["alert_id"],evidence)
        mongo_repo.upsert_fraud_evidence(txn_id,evidence)
        mongo_repo.insert_raw_event(outbox_id,payload)
        return True

outbox_worker=OutboxWorker()

def run_outbox_worker_loop(stop_event=None,poll_interval=2.0):
    stop_event=stop_event or Event()
    while not stop_event.is_set():
        try:
            outbox_worker.process_pending_events(stop_event=stop_event)
        except Exception:
            logger.exception("Outbox processing unavailable")
        stop_event.wait(poll_interval)
