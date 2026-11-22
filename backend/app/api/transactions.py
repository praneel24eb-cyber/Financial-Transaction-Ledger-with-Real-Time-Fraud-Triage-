from datetime import date
from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from backend.app.models.schemas import TransferRequest, TransferResponse
from backend.app.services.ledger_service import ledger_service
from backend.app.services import query_service as queries
from backend.app.api.security import get_current_role

router = APIRouter(prefix="/transactions", tags=["Transactions"])

@router.post("", response_model=TransferResponse, status_code=201)
def initiate_transfer(payload: TransferRequest,
    idempotency_key: Annotated[str, Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")],
    role: str = Depends(get_current_role)):
    return ledger_service.execute_transfer(**payload.model_dump(), request_key=idempotency_key, actor=role)

@router.get("")
def list_recent_transactions(account_id: int | None = Query(None,gt=0),
    status: str | None = Query(None,pattern="^(PENDING|COMMITTED|ROLLED_BACK)$"),
    decision: str | None = Query(None,pattern="^(APPROVE|REVIEW|ROLLBACK)$"),
    date_from: date | None = None, date_to: date | None = None,
    limit: int = Query(20,ge=1,le=100), offset: int = Query(0,ge=0)):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422,"Start date must precede end date.")
    return queries.transactions(account_id,status,decision,date_from,date_to,limit,offset)

@router.get("/account/{account_id}")
def get_account_transaction_history(account_id: int, limit: int = Query(20,ge=1,le=100), offset: int = Query(0,ge=0)):
    return queries.select("""SELECT l.*,t.status,f.decision FROM LEDGER_ENTRY l
        JOIN "transaction" t ON l.txn_id=t.txn_id LEFT JOIN FRAUD_RESULT f ON f.txn_id=t.txn_id
        WHERE l.account_id=%s ORDER BY l.entry_id DESC LIMIT %s OFFSET %s""", (account_id,limit,offset))

@router.get("/{txn_id}")
def get_transaction_detail(txn_id: int):
    rows = queries.select('SELECT * FROM "transaction" WHERE txn_id=%s', (txn_id,))
    if not rows:
        raise HTTPException(404,"Transaction not found.")
    fraud = queries.select("SELECT * FROM FRAUD_RESULT WHERE txn_id=%s", (txn_id,))
    return dict(transaction=rows[0], ledger_entries=queries.select(
        "SELECT * FROM LEDGER_ENTRY WHERE txn_id=%s ORDER BY entry_id", (txn_id,)),
        fraud_result=fraud[0] if fraud else None)