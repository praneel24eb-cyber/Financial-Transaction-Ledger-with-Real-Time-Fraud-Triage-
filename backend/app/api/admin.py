import logging
from fastapi import APIRouter, Depends, HTTPException
from backend.app.api.security import require_admin
from backend.app.config import settings
from backend.app.repositories.db import db_manager
from backend.app.repositories.redis_repo import redis_repo
from backend.app.repositories.mongo_repo import mongo_repo
from backend.app.fraud.infer import fraud_engine
from backend.app.services.query_service import select
from backend.app.workers.outbox_worker import outbox_worker

logger=logging.getLogger(__name__)
router=APIRouter(prefix="/admin",tags=["Administration"],dependencies=[Depends(require_admin)])

@router.get("/status")
def service_status():
    services={}
    for name,check in [("database",db_manager.check_ready),("redis",redis_repo.ping),("mongodb",mongo_repo.ping)]:
        if name != "database" and settings.AUXILIARY_MODE == "memory":
            services[name]="DEMO_MEMORY"
            continue
        try:
            check()
            services[name]="AVAILABLE"
        except Exception:
            logger.exception("Admin status check failed for %s",name)
            services[name]="UNAVAILABLE"
    model_meta=fraud_engine.model_meta
    model_loaded=(isinstance(model_meta,dict)
        and callable(getattr(model_meta.get("model"),"decision_function",None)))
    return dict(services=services,database_mode=settings.DATABASE_MODE,
        auxiliary_mode=settings.AUXILIARY_MODE,
        model_status="LOADED" if model_loaded else "FAILSAFE_FALLBACK",
        model_version=model_meta.get("version") if model_loaded else "FAILSAFE_FALLBACK",
        model_path=settings.MODEL_PATH,
        audit_supported=db_manager.use_postgres,
        notice="Demonstration roles are not authentication. SQLite does not provide PostgreSQL audit or isolation guarantees.")

@router.get("/outbox/status")
def get_outbox_queue_status():
    rows=select("SELECT status,COUNT(*) AS count FROM OUTBOX GROUP BY status")
    counts={r["status"].lower():r["count"] for r in rows}
    return dict(pending=counts.get("pending",0),sent=counts.get("sent",0),failed=counts.get("failed",0),
        delivery_mode=settings.AUXILIARY_MODE,
        recent=select("SELECT outbox_id,txn_id,status,attempts,next_attempt_at,last_error FROM OUTBOX ORDER BY outbox_id DESC LIMIT 20"))

@router.post("/outbox/process")
def process_outbox_now():
    if settings.AUXILIARY_MODE != "durable":
        raise HTTPException(409,"Durable delivery is disabled in memory demo mode. Events remain pending.")
    return {"processed":outbox_worker.process_pending_events()}

@router.post("/seed")
def trigger_database_seed():
    raise HTTPException(409,"Seeding is an explicit CLI operation on an empty database; web resets are disabled.")

@router.get("/benchmarks")
def get_benchmark_report():
    return dict(provenance="Historical illustrative estimates; not measurements from this machine.",
        isolation_levels=[
            dict(level="READ COMMITTED",estimated_tps=1240),
            dict(level="REPEATABLE READ",estimated_tps=860),
            dict(level="SERIALIZABLE",estimated_tps=410)],
        model_evaluation="Synthetic data only; see benchmarking/evaluate_fraud_metrics.py.",
        concurrency="Run the concurrency demonstration only on a disposable database.")

@router.post("/materialized-views/refresh")
def refresh_materialized_views():
    if not db_manager.use_postgres:
        raise HTTPException(501,"Materialized views require PostgreSQL.")
    # One transaction per view: failure cannot undo a previously reported success.
    results={}
    for view in ["mv_account_balances","mv_daily_transaction_summary"]:
        try:
            with db_manager.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(f"REFRESH MATERIALIZED VIEW CONCURRENTLY {view}")
                conn.commit()
            results[view]="REFRESHED"
        except Exception:
            logger.exception("Materialized view refresh failed for %s",view)
            results[view]="UNAVAILABLE: check application logs; refresh may require the schema-owner role"
    return {"views":results}