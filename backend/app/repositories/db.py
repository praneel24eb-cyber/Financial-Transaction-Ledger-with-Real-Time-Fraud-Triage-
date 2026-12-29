"""Explicit database adapters. Connections never silently change backend."""
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
import psycopg2
from psycopg2.extras import RealDictCursor
from backend.app.config import settings

class SQLiteCursor:
    def __init__(self, cursor):
        self.cursor = cursor

    def execute(self, query, params=None):
        # Only parameter markers differ; callers choose dialect-specific SQL explicitly.
        args = tuple(str(p) if isinstance(p, Decimal) else p for p in (params or ()))
        self.cursor.execute(query.replace("%s", "?"), args)
        return self

    def fetchone(self):
        row = self.cursor.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self):
        return [dict(row) for row in self.cursor.fetchall()]

    @property
    def rowcount(self):
        return self.cursor.rowcount

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.cursor.close()

class SQLiteConnection:
    def __init__(self, connection):
        self.connection = connection
    def cursor(self):
        return SQLiteCursor(self.connection.cursor())
    def commit(self):
        self.connection.commit()
    def rollback(self):
        self.connection.rollback()
    def close(self):
        self.connection.close()

class DatabaseManager:
    @property
    def use_postgres(self):
        return settings.DATABASE_MODE == "postgres"

    @property
    def sqlite_path(self):
        return settings.SQLITE_PATH

    @contextmanager
    def get_connection(self):
        if self.use_postgres:
            conn = psycopg2.connect(host=settings.POSTGRES_HOST, port=settings.POSTGRES_PORT,
                dbname=settings.POSTGRES_DB, user=settings.POSTGRES_USER,
                password=settings.POSTGRES_PASSWORD, connect_timeout=3,
                cursor_factory=RealDictCursor, options="-c timezone=UTC -c statement_timeout=15000")
        else:
            # mode=rw prevents a bad path from creating an empty database during a read.
            path = Path(settings.SQLITE_PATH).resolve()
            raw = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=15)
            raw.row_factory = sqlite3.Row
            raw.execute("PRAGMA foreign_keys=ON")
            conn = SQLiteConnection(raw)
        try:
            yield conn
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def begin_write(self, cur, isolation="READ COMMITTED"):
        if self.use_postgres:
            if isolation not in {"READ COMMITTED", "REPEATABLE READ", "SERIALIZABLE"}:
                raise ValueError("Unsupported isolation level")
            cur.execute(f"SET TRANSACTION ISOLATION LEVEL {isolation}")
            # All application mutations acquire this before row locks.
            cur.execute("SELECT pg_advisory_xact_lock(99999)")
        else:
            cur.execute("BEGIN IMMEDIATE")

    def init_db(self):
        """Explicit CLI/test operation, never called during application startup."""
        directory = Path(__file__).resolve().parents[1] / "database"
        if self.use_postgres:
            with self.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute((directory / "schema.sql").read_text(encoding="utf-8"))
                    cur.execute((directory / "migrations/001_repair.sql").read_text(encoding="utf-8"))
                    cur.execute((directory / "triggers.sql").read_text(encoding="utf-8"))
                conn.commit()
        else:
            path = Path(settings.SQLITE_PATH)
            path.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(path) as conn:
                conn.executescript((directory / "sqlite.sql").read_text(encoding="utf-8"))
                additions = {
                    "ACCOUNT": {"opening_balance": "TEXT"},
                    "TRANSACTION": {"source_account_id": "INTEGER", "destination_account_id": "INTEGER", "requested_amount": "TEXT"},
                    "ANALYST_REVIEW": {"notes": "TEXT NOT NULL DEFAULT ''"},
                    "OUTBOX": {"next_attempt_at": "TEXT", "last_error": "TEXT"},
                }
                for table, fields in additions.items():
                    columns = {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}
                    for name, definition in fields.items():
                        if name not in columns:
                            conn.execute(f'ALTER TABLE "{table}" ADD COLUMN {name} {definition}')
                conn.execute("INSERT OR IGNORE INTO SCHEMA_VERSION(version) VALUES (1)")
                conn.commit()

    def check_ready(self):
        with self.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT version FROM SCHEMA_VERSION WHERE version = 1")
                if not cur.fetchone():
                    raise RuntimeError("Database migration required")

db_manager = DatabaseManager()

def compute_audit_hash(prev_hash, table_name, operation, old_data, new_data):
    prev_hash = prev_hash or "0" * 64
    old = json.dumps(old_data, sort_keys=True) if old_data else ""
    new = json.dumps(new_data, sort_keys=True) if new_data else ""
    digest = hashlib.sha256(f"{prev_hash}|{table_name}|{operation}|{old}|{new}".encode()).hexdigest()
    return prev_hash, digest