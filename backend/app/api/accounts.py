from fastapi import APIRouter, HTTPException, Depends
from backend.app.models.schemas import AccountCreate, AccountResponse
from backend.app.repositories.db import db_manager
from backend.app.services.ledger_service import ledger_service, utcnow
from backend.app.services import query_service as queries
from backend.app.api.security import require_admin

router = APIRouter(prefix="/accounts",tags=["Accounts"])

@router.get("")
def list_accounts():
    return queries.list_accounts()

@router.post("", response_model=AccountResponse,status_code=201,dependencies=[Depends(require_admin)])
def create_account(payload: AccountCreate):
    with db_manager.get_connection() as conn:
        with conn.cursor() as cur:
            db_manager.begin_write(cur)
            cur.execute("SELECT customer_id FROM CUSTOMER WHERE customer_id=%s", (payload.customer_id,))
            if not cur.fetchone():
                raise HTTPException(404,"Customer not found.")
            cur.execute("""INSERT INTO ACCOUNT(customer_id,account_type,balance,opening_balance,status,created_at)
                VALUES (%s,%s,%s,%s,'ACTIVE',%s) RETURNING *""",
                (payload.customer_id,payload.account_type,payload.initial_balance,payload.initial_balance,utcnow()))
            row = cur.fetchone()
            conn.commit()
            return row

@router.get("/reconcile/all",dependencies=[Depends(require_admin)])
def reconcile_all_accounts():
    return ledger_service.reconcile_balances()

@router.get("/{account_id}/reconcile",dependencies=[Depends(require_admin)])
def reconcile_single_account(account_id: int):
    results=ledger_service.reconcile_balances(account_id)
    if not results:
        raise HTTPException(404,"Account not found.")
    return results[0]

@router.get("/{account_id}/devices")
def account_devices(account_id: int):
    return queries.select("""SELECT d.device_id,d.fingerprint FROM DEVICE d JOIN ACCOUNT a
        ON a.customer_id=d.customer_id WHERE a.account_id=%s ORDER BY d.device_id""", (account_id,))

@router.get("/{account_id}",response_model=AccountResponse)
def get_account(account_id: int):
    rows=queries.select("SELECT * FROM ACCOUNT WHERE account_id=%s",(account_id,))
    if not rows:
        raise HTTPException(404,"Account not found.")
    return rows[0]