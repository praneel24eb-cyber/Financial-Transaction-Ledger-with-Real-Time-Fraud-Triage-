"""Atomic double-entry transfers with fraud gating and retry-safe request keys."""
import hashlib
import json
import logging
import random
import time
from datetime import datetime, timezone
from decimal import Decimal
from fastapi import HTTPException
from pydantic import ValidationError
from backend.app.models.schemas import TransferRequest
from backend.app.repositories.db import db_manager
from backend.app.fraud.features import extract_fraud_features
from backend.app.fraud.infer import fraud_engine

logger = logging.getLogger(__name__)
CENT = Decimal("0.01")
MAX_MONEY = Decimal("999999999999.99")

def money(value):
    return Decimal(str(value)).quantize(CENT)

def utcnow():
    return datetime.now(timezone.utc).isoformat()

class LedgerService:
    @staticmethod
    def execute_transfer(source_account_id, destination_account_id, amount, device_id=None,
                         merchant_id=None, isolation_level="READ COMMITTED",
                         max_retries=3, base_backoff=0.05, request_key=None, actor="customer"):
        try:
            payload = TransferRequest(source_account_id=source_account_id,
                destination_account_id=destination_account_id, amount=amount,
                device_id=device_id, merchant_id=merchant_id, isolation_level=isolation_level)
        except ValidationError:
            raise HTTPException(422, "Invalid transfer fields or monetary precision.")
        if payload.source_account_id == payload.destination_account_id:
            raise HTTPException(400, "Source and destination accounts must differ.")
        if not db_manager.use_postgres and isolation_level != "READ COMMITTED":
            raise HTTPException(400, "PostgreSQL isolation levels are unavailable in SQLite demo mode.")
        digest = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
        scope = f"{actor}:{source_account_id}"
        for attempt in range(max_retries + 1):
            try:
                return LedgerService._do_transfer(payload, scope, request_key, digest)
            except HTTPException:
                raise
            except Exception as error:
                retryable = getattr(error, "pgcode", None) in {"40001", "40P01"}
                if retryable and attempt < max_retries:
                    time.sleep(base_backoff * 2**attempt + random.uniform(0, 0.025))
                    continue
                logger.exception("Transfer failed")
                raise HTTPException(503 if retryable else 500,
                    "Transfer could not be completed. Retry with the same request key.")
        raise HTTPException(503, "Transfer unavailable.")

    @staticmethod
    def _do_transfer(payload, scope, request_key, digest):
        src, dst, amount = payload.source_account_id, payload.destination_account_id, money(payload.amount)
        with db_manager.get_connection() as conn:
            with conn.cursor() as cur:
                db_manager.begin_write(cur, payload.isolation_level)
                if request_key:
                    cur.execute("""INSERT INTO TRANSFER_REQUEST(scope,request_key,request_hash)
                        VALUES (%s,%s,%s) ON CONFLICT(scope,request_key) DO NOTHING""",
                        (scope, request_key, digest))
                    cur.execute("SELECT request_hash,response FROM TRANSFER_REQUEST WHERE scope=%s AND request_key=%s",
                                (scope, request_key))
                    saved = cur.fetchone()
                    if saved["request_hash"] != digest:
                        raise HTTPException(409, "Request key already used for a different transfer.")
                    if saved["response"]:
                        return json.loads(saved["response"]) if isinstance(saved["response"], str) else saved["response"]
                query = "SELECT account_id,customer_id,balance,status FROM ACCOUNT WHERE account_id IN (%s,%s) ORDER BY account_id"
                if db_manager.use_postgres:
                    query += " FOR UPDATE"
                cur.execute(query, tuple(sorted([src, dst])))
                accounts = {row["account_id"]: row for row in cur.fetchall()}
                if src not in accounts or dst not in accounts:
                    raise HTTPException(404, "Source or destination account not found.")
                if any(row["status"] != "ACTIVE" for row in accounts.values()):
                    raise HTTPException(403, "Both accounts must be active.")
                source_balance, destination_balance = money(accounts[src]["balance"]), money(accounts[dst]["balance"])
                if source_balance < amount:
                    raise HTTPException(402, "Insufficient funds.")
                if destination_balance + amount > MAX_MONEY:
                    raise HTTPException(422, "Destination balance would exceed the supported limit.")
                if payload.device_id:
                    cur.execute("SELECT customer_id FROM DEVICE WHERE device_id=%s", (payload.device_id,))
                    device = cur.fetchone()
                    if not device or device["customer_id"] != accounts[src]["customer_id"]:
                        raise HTTPException(422, "Selected device does not belong to the source customer.")
                if payload.merchant_id:
                    cur.execute("SELECT merchant_id FROM MERCHANT WHERE merchant_id=%s", (payload.merchant_id,))
                    if not cur.fetchone():
                        raise HTTPException(422, "Merchant not found.")
                features = extract_fraud_features(src, float(amount), payload.device_id, payload.merchant_id, cursor=cur)
                risk, decision, version = fraud_engine.score_transaction(features)
                state = "ROLLED_BACK" if decision == "ROLLBACK" else "COMMITTED"
                now = utcnow()
                cur.execute("""INSERT INTO "transaction"
                    (txn_type,status,merchant_id,device_id,initiated_at,source_account_id,destination_account_id,requested_amount)
                    VALUES ('TRANSFER',%s,%s,%s,%s,%s,%s,%s) RETURNING txn_id""",
                    (state,payload.merchant_id,payload.device_id,now,src,dst,amount))
                txn_id = cur.fetchone()["txn_id"]
                if decision == "ROLLBACK":
                    cur.execute("UPDATE ACCOUNT SET status='FROZEN' WHERE account_id=%s", (src,))
                else:
                    for account, direction in [(src, "DEBIT"), (dst, "CREDIT")]:
                        cur.execute("""INSERT INTO LEDGER_ENTRY(txn_id,account_id,direction,amount,created_at)
                            VALUES (%s,%s,%s,%s,%s)""", (txn_id,account,direction,amount,now))
                    source_balance -= amount
                    destination_balance += amount
                    cur.execute("UPDATE ACCOUNT SET balance=%s WHERE account_id=%s", (source_balance,src))
                    cur.execute("UPDATE ACCOUNT SET balance=%s WHERE account_id=%s", (destination_balance,dst))
                cur.execute("""INSERT INTO FRAUD_RESULT(txn_id,risk_score,model_version,decision,created_at)
                    VALUES (%s,%s,%s,%s,%s) RETURNING result_id""", (txn_id,risk,version,decision,now))
                result_id = cur.fetchone()["result_id"]
                alert_id = None
                if decision != "APPROVE":
                    cur.execute("""INSERT INTO FRAUD_ALERT(result_id,severity,status,created_at)
                        VALUES (%s,%s,'OPEN',%s) RETURNING alert_id""",
                        (result_id, "HIGH" if decision == "ROLLBACK" else "MEDIUM", now))
                    alert_id = cur.fetchone()["alert_id"]
                event = dict(txn_id=txn_id,alert_id=alert_id,source_account_id=src,destination_account_id=dst,
                    amount=format(amount,".2f"),device_id=payload.device_id,merchant_id=payload.merchant_id,
                    risk_score=risk,decision=decision,model_version=version,features=features,occurred_at=now)
                cur.execute("""INSERT INTO OUTBOX(txn_id,event_type,payload,status,attempts,created_at)
                    VALUES (%s,%s,%s,'PENDING',0,%s)""",
                    (txn_id,"HIGH_RISK_ROLLBACK" if decision == "ROLLBACK" else "LEDGER_POSTED",json.dumps(event),now))
                messages = {"APPROVE":"Transfer completed.", "REVIEW":"Transfer completed and flagged for analyst review.",
                            "ROLLBACK":"Transfer declined. Contact support; the source account is frozen."}
                result = dict(txn_id=txn_id,status=state,message=messages[decision],risk_score=risk,
                    decision=decision,model_version=version,amount=format(amount,".2f"),
                    source_balance=format(source_balance,".2f"),destination_balance=format(destination_balance,".2f"))
                if request_key:
                    cur.execute("UPDATE TRANSFER_REQUEST SET response=%s WHERE scope=%s AND request_key=%s",
                                (json.dumps(result),scope,request_key))
                conn.commit()
                return result

    @staticmethod
    def reconcile_balances(account_id=None):
        with db_manager.get_connection() as conn:
            with conn.cursor() as cur:
                query = "SELECT account_id,customer_id,account_type,status,balance,opening_balance FROM ACCOUNT"
                cur.execute(query + (" WHERE account_id=%s" if account_id else "") + " ORDER BY account_id",
                            (account_id,) if account_id else ())
                accounts = cur.fetchall()
                results = []
                for account in accounts:
                    cur.execute("SELECT direction,amount FROM LEDGER_ENTRY WHERE account_id=%s", (account["account_id"],))
                    entries = cur.fetchall()
                    movement = sum((money(e["amount"]) * (1 if e["direction"] == "CREDIT" else -1) for e in entries), Decimal(0))
                    expected = money(account["opening_balance"]) + movement if account["opening_balance"] is not None else None
                    discrepancy = money(account["balance"]) - expected if expected is not None else None
                    results.append(dict(account_id=account["account_id"],cached_balance=format(money(account["balance"]),".2f"),
                        opening_balance=str(account["opening_balance"]) if account["opening_balance"] is not None else None,
                        net_ledger_movement=format(movement,".2f"), expected_balance=format(expected,".2f") if expected is not None else None,
                        discrepancy=format(discrepancy,".2f") if discrepancy is not None else None, total_ledger_entries=len(entries),
                        verdict="UNKNOWN_OPENING_BALANCE" if expected is None else ("MATCH" if discrepancy == 0 else "MISMATCH")))
                return results

ledger_service = LedgerService()