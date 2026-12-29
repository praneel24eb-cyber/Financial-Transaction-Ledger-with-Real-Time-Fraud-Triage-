import sqlite3
import psycopg2
from fastapi import APIRouter, HTTPException
from backend.app.models.schemas import CustomerCreate, CustomerResponse
from backend.app.repositories.db import db_manager
from backend.app.services.ledger_service import utcnow
from backend.app.services.query_service import select
from backend.app.api.security import require_admin
from fastapi import Depends

router=APIRouter(prefix="/customers",tags=["Customers"])

@router.post("",response_model=CustomerResponse,status_code=201,dependencies=[Depends(require_admin)])
def create_customer(payload: CustomerCreate):
    try:
        with db_manager.get_connection() as conn:
            with conn.cursor() as cur:
                db_manager.begin_write(cur)
                cur.execute("""INSERT INTO CUSTOMER(name,email,kyc_status,created_at)
                    VALUES (%s,%s,%s,%s) RETURNING *""",(payload.name,payload.email,payload.kyc_status,utcnow()))
                row=cur.fetchone()
                conn.commit()
                return row
    except (psycopg2.errors.UniqueViolation,sqlite3.IntegrityError):
        raise HTTPException(409,"Customer email already exists.")

@router.get("/{customer_id}",response_model=CustomerResponse)
def get_customer(customer_id: int):
    rows=select("SELECT * FROM CUSTOMER WHERE customer_id=%s",(customer_id,))
    if not rows:
        raise HTTPException(404,"Customer not found.")
    return rows[0]