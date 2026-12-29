from pathlib import Path
from typing import Literal
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]

class Settings(BaseSettings):
    APP_NAME: str = "LedgerGuard"
    LEDGER_DEBUG: bool = False
    DATABASE_MODE: Literal["postgres", "sqlite"] = "postgres"
    SQLITE_PATH: str = str(ROOT / "ledger.db")
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "ledger_db"
    POSTGRES_USER: str = "ledger_app_role"
    POSTGRES_PASSWORD: str = ""
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_NAMESPACE: str = "ledgerguard"
    MONGO_URI: str = "mongodb://localhost:27017"
    MONGO_DB_NAME: str = "fraud_triage_db"
    AUXILIARY_MODE: Literal["durable", "memory"] = "durable"
    MODEL_PATH: str = str(ROOT / "backend/app/fraud/isolation_forest.joblib")
    MODEL_VERSION: str = "if-v1.0"
    START_WORKER: bool = True
    TESTING: bool = False
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
