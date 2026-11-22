import hashlib
import json
from fastapi import HTTPException
from backend.app.repositories.db import db_manager

class AuditService:
    @staticmethod
    def require_postgres():
        if not db_manager.use_postgres:
            raise HTTPException(501,"Cryptographic database audit is available only in PostgreSQL mode.")

    @staticmethod
    def record_audit_entry(conn,table_name,operation,old_data=None,new_data=None):
        AuditService.require_postgres()
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(99999)")
            cur.execute("SELECT row_hash FROM AUDIT_CHAIN_HEAD WHERE singleton=TRUE FOR UPDATE")
            previous=cur.fetchone()["row_hash"]
            cur.execute("SELECT %s::jsonb::text AS old_text,%s::jsonb::text AS new_text",
                        (json.dumps(old_data) if old_data is not None else None,json.dumps(new_data) if new_data is not None else None))
            texts=cur.fetchone()
            digest=hashlib.sha256(f"{previous}|{table_name}|{operation}|{texts['old_text'] or ''}|{texts['new_text'] or ''}".encode()).hexdigest()
            cur.execute("""INSERT INTO AUDIT_LOG(table_name,operation,old_data,new_data,prev_hash,row_hash)
                VALUES (%s,%s,%s,%s,%s,%s)""",(table_name,operation,texts["old_text"],texts["new_text"],previous,digest))
            cur.execute("UPDATE AUDIT_CHAIN_HEAD SET row_hash=%s WHERE singleton=TRUE",(digest,))

    @staticmethod
    def verify_hash_chain():
        AuditService.require_postgres()
        with db_manager.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT audit_id,table_name,operation,old_data::text AS old_text,
                    new_data::text AS new_text,prev_hash,row_hash FROM AUDIT_LOG ORDER BY audit_id""")
                rows=cur.fetchall()
        previous="0"*64
        for row in rows:
            expected=hashlib.sha256(f"{previous}|{row['table_name']}|{row['operation']}|{row['old_text'] or ''}|{row['new_text'] or ''}".encode()).hexdigest()
            if row["prev_hash"] != previous or row["row_hash"] != expected:
                return dict(is_valid=False,total_rows=len(rows),tampered_audit_id=row["audit_id"],
                    message=f"Hash or predecessor mismatch at audit row {row['audit_id']}.")
            previous=row["row_hash"]
        return dict(is_valid=True,total_rows=len(rows),tampered_audit_id=None,
            message=f"Verified {len(rows)} stored rows. An unanchored chain cannot prove that its tail was not removed.")

audit_service=AuditService()