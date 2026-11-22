from fastapi import APIRouter, Depends, HTTPException, Query
from backend.app.api.security import require_analyst_or_admin
from backend.app.models.schemas import AnalystReviewCreate, AnalystReviewResponse
from backend.app.repositories.db import db_manager
from backend.app.services import query_service as queries
from backend.app.services.ledger_service import utcnow

router=APIRouter(prefix="/fraud",tags=["Fraud triage"],dependencies=[Depends(require_analyst_or_admin)])

@router.get("/alerts")
def list_fraud_alerts(status_filter: str | None = Query(None,pattern="^(OPEN|REVIEWED|DISMISSED)$"),
    severity: str | None = Query(None,pattern="^(LOW|MEDIUM|HIGH)$"),
    limit: int = Query(50,ge=1,le=100),offset: int = Query(0,ge=0)):
    return queries.alerts(status_filter,severity,limit,offset)

@router.get("/analysts")
def list_analysts():
    return queries.select("SELECT * FROM ANALYST ORDER BY analyst_id")

@router.post("/alerts/{alert_id}/review",response_model=AnalystReviewResponse,status_code=201)
def submit_analyst_review(alert_id: int, payload: AnalystReviewCreate):
    with db_manager.get_connection() as conn:
        with conn.cursor() as cur:
            db_manager.begin_write(cur)
            query="SELECT status FROM FRAUD_ALERT WHERE alert_id=%s"
            cur.execute(query + (" FOR UPDATE" if db_manager.use_postgres else ""),(alert_id,))
            alert=cur.fetchone()
            if not alert:
                raise HTTPException(404,"Alert not found.")
            if alert["status"] != "OPEN":
                raise HTTPException(409,"This alert has already been closed.")
            cur.execute("SELECT analyst_id FROM ANALYST WHERE analyst_id=%s",(payload.analyst_id,))
            if not cur.fetchone():
                raise HTTPException(404,"Analyst not found.")
            cur.execute("""INSERT INTO ANALYST_REVIEW(alert_id,analyst_id,decision,notes,reviewed_at)
                VALUES (%s,%s,%s,%s,%s) RETURNING *""",
                (alert_id,payload.analyst_id,payload.decision,payload.notes.strip(),utcnow()))
            review=cur.fetchone()
            state={"CONFIRM_FRAUD":"REVIEWED","FALSE_POSITIVE":"DISMISSED","ESCALATE":"OPEN"}[payload.decision]
            cur.execute("UPDATE FRAUD_ALERT SET status=%s WHERE alert_id=%s",(state,alert_id))
            conn.commit()
            return review