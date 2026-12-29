import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, Request, Depends, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from backend.app.config import settings
from backend.app.repositories.db import db_manager
from backend.app.fraud.infer import fraud_engine
from backend.app.workers.outbox_worker import run_outbox_worker_loop
from backend.app.api import customers,accounts,transactions,fraud,audit,admin,graph
from backend.app.api.security import get_current_role
from backend.app.services.query_service import select

logging.basicConfig(level=logging.INFO)
logger=logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app):
    fraud_engine._load_model()
    stop=threading.Event()
    worker=None
    if settings.START_WORKER and not settings.TESTING and settings.AUXILIARY_MODE == "durable":
        worker=threading.Thread(target=run_outbox_worker_loop,args=(stop,),daemon=True)
        worker.start()
    yield
    stop.set()
    if worker:
        worker.join(timeout=20)

app=FastAPI(title=settings.APP_NAME,version="1.1.0",lifespan=lifespan,
    description="Academic double-entry ledger with fraud triage. Caller-selected roles are demonstration controls, not authentication.")
PROJECT_ROOT=Path(__file__).resolve().parents[2]
FRONTEND_DIR=PROJECT_ROOT/"frontend"
app.mount("/static",StaticFiles(directory=str(FRONTEND_DIR/"static")),name="static")
templates=Jinja2Templates(directory=str(FRONTEND_DIR/"templates"))

for router in [customers.router,accounts.router,transactions.router,fraud.router,audit.router,admin.router,graph.router]:
    app.include_router(router,prefix="/api/v1",dependencies=[Depends(get_current_role)])

@app.exception_handler(Exception)
async def unexpected_error(request: Request,error: Exception):
    logger.error("Request failed: %s %s",request.method,request.url.path,exc_info=error)
    return JSONResponse(status_code=503,content={"detail":"Service unavailable. Check database configuration and migrations; no success has been confirmed."})

class RoleSwitchPayload(BaseModel):
    role: Literal["customer","analyst","admin"]

@app.post("/api/v1/auth/role")
def set_active_role(payload: RoleSwitchPayload,response: Response):
    response.set_cookie("user_role",payload.role,path="/",max_age=86400,samesite="strict",httponly=True)
    return {"role":payload.role}

@app.get("/health/live")
def liveness():
    return {"status":"alive"}

@app.get("/health/ready")
def readiness():
    try:
        db_manager.check_ready()
        return {"status":"ready","database_mode":settings.DATABASE_MODE}
    except Exception:
        return JSONResponse(status_code=503,content={"status":"unavailable","detail":"Database unavailable or migration required."})

@app.get("/api/v1/merchants",dependencies=[Depends(get_current_role)])
def merchants():
    return select("SELECT merchant_id,name,country FROM MERCHANT ORDER BY merchant_id")

def render_page(request,name,title,allowed=None):
    role=get_current_role(request)
    forbidden=allowed is not None and role not in allowed
    return templates.TemplateResponse(request=request,name="forbidden.html" if forbidden else name+".html",
        context={"current_role":role,"active_page":name,"page_title":title,
                 "database_mode":settings.DATABASE_MODE},status_code=403 if forbidden else 200)

@app.get("/")
def page_dashboard(request: Request):
    return render_page(request,"index","Overview")

@app.get("/ui/transfer")
def page_transfer(request: Request):
    return render_page(request,"transfer","Transfer money")

@app.get("/ui/history")
def page_history(request: Request):
    return render_page(request,"history","Transaction history")

@app.get("/ui/alerts")
def page_alerts(request: Request):
    return render_page(request,"alerts","Fraud review",{"analyst","admin"})

@app.get("/ui/network")
def page_network(request: Request):
    return render_page(request,"network","Transaction network",{"analyst","admin"})

@app.get("/ui/audit")
def page_audit(request: Request):
    return render_page(request,"audit","Audit trail",{"admin"})

@app.get("/ui/benchmarks")
def page_benchmarks(request: Request):
    return render_page(request,"benchmarks","System operations",{"admin"})

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.app.main:app",host="127.0.0.1",port=8000,reload=True)