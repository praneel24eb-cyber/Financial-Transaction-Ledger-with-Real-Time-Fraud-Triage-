from fastapi import APIRouter,Depends,Query
from backend.app.api.security import require_admin
from backend.app.services.audit_service import audit_service
from backend.app.services.query_service import select

router=APIRouter(prefix="/audit",tags=["Audit"],dependencies=[Depends(require_admin)])

@router.get("/verify/chain")
def verify_audit_hash_chain():
    return audit_service.verify_hash_chain()

@router.get("/{table_name}")
def get_audit_trail_for_table(table_name: str,limit: int=Query(50,ge=1,le=200),offset: int=Query(0,ge=0)):
    audit_service.require_postgres()
    query="SELECT * FROM AUDIT_LOG"
    args=[]
    if table_name.lower() != "all":
        query+=" WHERE LOWER(table_name)=%s"
        args.append(table_name.lower())
    return select(query+" ORDER BY audit_id DESC LIMIT %s OFFSET %s",(*args,limit,offset))