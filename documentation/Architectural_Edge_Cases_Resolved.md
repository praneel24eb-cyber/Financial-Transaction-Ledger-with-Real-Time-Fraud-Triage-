# Architectural Edge Cases & System Hardening Report

> Historical snapshot from 2 November 2026. Its implementation notes and test counts may not match the current code. For current validation and outstanding work, see [LedgerGuard_Implementation_Record.md](./LedgerGuard_Implementation_Record.md).

**Branch:** `fix/architectural-edge-cases`

**Date:** November 2, 2026

**Test Suite Status:** 16 Passed, 0 Failed (`pytest -v tests/`)

---

## Executive Summary

This document details the audit findings, architectural vulnerabilities identified, and the technical solutions implemented across the repository. A total of **5 major architectural edge cases** were identified and resolved, along with complementary database schema updates and test suite stabilization.

---

## 1. Audit Log Hash-Chain Concurrency (SHA-256 Fork Prevention)

### The Issue
- **Files:** `backend/app/database/triggers.sql` & `backend/app/services/audit_service.py`
- **Problem:** When concurrent transactions executed write operations on audited tables (`CUSTOMER`, `ACCOUNT`, `LEDGER_ENTRY`, `TRANSACTION`, `DEVICE`, `MERCHANT`, `ANALYST`, etc.), the trigger function retrieved the latest hash using:
  ```sql
  SELECT row_hash INTO v_prev_hash FROM AUDIT_LOG ORDER BY audit_id DESC LIMIT 1;
  ```
- **Vulnerability:** Under concurrent execution, two simultaneous transactions could read the identical `v_prev_hash` before either committed. This created a split/fork in the SHA-256 hash chain, causing tamper verification to fail during high-throughput benchmarking.

### The Fix
1. **Advisory Lock in Trigger Function:** Added a transaction-level advisory lock (`pg_advisory_xact_lock(99999)`) inside `audit_trigger_func()` in `triggers.sql`:
   ```sql
   -- Transaction-level advisory lock serializes hash chaining under concurrent inserts
   PERFORM pg_advisory_xact_lock(99999);
   ```
2. **Locking in Audit Service:** Wrapped manual audit record insertions in `audit_service.py` with the same advisory lock.
3. **Trigger-Consistent Verification:** Updated `verify_hash_chain()` in `audit_service.py` to retrieve the exact JSON text stored by PostgreSQL (`old_data::text` / `new_data::text`), ensuring 100% hash calculation parity between the database trigger and application-level verification.

---

## 2. High-Risk Fraud Rollback & Account Freeze Persistence

### The Issue
- **File:** `backend/app/services/ledger_service.py`
- **Problem:** When a transaction received a high risk score (> 80, triage decision = `ROLLBACK`), the transfer was aborted and the account flagged as `FROZEN`.
- **Vulnerability:** If an unexpected error or exception occurred later in the request pipeline or if the database connection rolled back, the `FROZEN` status update, the `TRANSACTION` record (`status = 'ROLLED_BACK'`), and the `FRAUD_RESULT` evidence were at risk of being wiped out by the rollback.

### The Fix
1. **Savepoint Isolation:** Introduced explicit PostgreSQL savepoint handling (`SAVEPOINT rollback_savepoint;`) for the rollback branch.
2. **Strict Ledger Skipping:** Ensured no `LEDGER_ENTRY` debits/credits or account balance deductions are ever executed on a `ROLLBACK` decision.
3. **Durable State Persistence:** Guaranteed that `UPDATE ACCOUNT SET status = 'FROZEN'`, `INSERT INTO TRANSACTION (status = 'ROLLED_BACK')`, `INSERT INTO FRAUD_RESULT`, `INSERT INTO FRAUD_ALERT`, and `INSERT INTO OUTBOX` are committed cleanly to PostgreSQL before returning, ensuring durable persistence of fraud state.

---

## 3. Outbox Worker Locking & Redis Retry Idempotency

### The Issue
- **Files:** `backend/app/workers/outbox_worker.py` & `backend/app/repositories/redis_repo.py`
- **Problem 1 (Race Condition in Polling):** The outbox worker polled `OUTBOX` rows using standard `SELECT ... WHERE status = 'PENDING' LIMIT 20;`. If background polling and a manual admin trigger (`/api/v1/admin/outbox/process`) executed at the same time, both would pick up and dispatch the exact same event.
- **Problem 2 (Non-Idempotent Redis Counters):** The worker performed a Redis `INCR` to track transaction velocity. If the subsequent MongoDB audit write failed, the worker would retry the event on the next cycle, causing Redis velocity to be incremented a second time for the same transaction.

### The Fix
1. **Row-Level Outbox Locking:** Added `FOR UPDATE SKIP LOCKED` to `outbox_worker.py`:
   ```sql
   SELECT outbox_id, txn_id, event_type, payload, status, attempts
   FROM OUTBOX
   WHERE status = 'PENDING' AND attempts < %s
   ORDER BY outbox_id ASC
   LIMIT 20
   FOR UPDATE SKIP LOCKED;
   ```
2. **Redis Velocity Idempotency Guard:** Updated `increment_velocity()` in `redis_repo.py` to accept `txn_id`. It sets an atomic idempotency key (`idemp:velocity:<account_id>:<txn_id>`) using `SET NX EX`. If an event is retried, Redis detects the existing key and skips the `INCR`, preserving strict velocity counting accuracy.

---

## 4. Non-Blocking Materialized View Refreshes

### The Issue
- **Files:** `backend/app/database/schema.sql` & `backend/app/api/admin.py`
- **Problem:** Standard `REFRESH MATERIALIZED VIEW` takes an `AccessExclusiveLock`, completely blocking concurrent `SELECT` queries and freezing dashboard reads during refresh intervals.
- **Vulnerability:** PostgreSQL requires a `UNIQUE INDEX` on all columns that identify rows to execute `REFRESH MATERIALIZED VIEW CONCURRENTLY`. While `mv_account_balances` had a unique index on `account_id`, `mv_daily_transaction_summary` only had a non-unique index on `summary_date`.

### The Fix
1. **Schema Unique Index:** Added a composite unique index in `schema.sql`:
   ```sql
   CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_daily_summary_unique
   ON mv_daily_transaction_summary(summary_date, txn_type, status);
   ```
2. **Concurrent Refresh Endpoint:** Created `POST /api/v1/admin/materialized-views/refresh` in `admin.py` that executes:
   ```sql
   REFRESH MATERIALIZED VIEW CONCURRENTLY mv_account_balances;
   REFRESH MATERIALIZED VIEW CONCURRENTLY mv_daily_transaction_summary;
   ```
   with safe rollback and standard fallback if the view has not yet been populated.

---

## 5. Path Portability & Robust ML Model Loading

### The Issue
- **Files:** `backend/app/main.py` & `backend/app/fraud/infer.py`
- **Problem:** Directory paths for static assets (`/static`), Jinja2 templates (`/templates`), and the Isolation Forest model file (`isolation_forest.joblib`) were resolved using relative string joining (`os.path.join(..., "..", "..")`).
- **Vulnerability:** When running test runners (pytest), launching scripts from subdirectories, or executing inside container environments with different working directories, relative path resolution failed with `FileNotFoundError` or caused model fallback mode.

### The Fix
1. **Main App Path Resolution:** Refactored `backend/app/main.py` to use `pathlib.Path(__file__).resolve().parent`:
   ```python
   from pathlib import Path
   APP_DIR = Path(__file__).resolve().parent
   PROJECT_ROOT = APP_DIR.parent.parent
   FRONTEND_DIR = PROJECT_ROOT / "frontend"
   STATIC_DIR = FRONTEND_DIR / "static"
   TEMPLATES_DIR = FRONTEND_DIR / "templates"
   ```
2. **Model Path Portability:** Refactored `_load_model()` in `backend/app/fraud/infer.py` to check `Path(__file__).resolve().parent / "isolation_forest.joblib"` directly before falling back to `settings.MODEL_PATH`, guaranteeing that the Isolation Forest model loads seamlessly from any directory.

---

## Additional Improvements & Bug Fixes

1. **Database Generator Cleanup (`backend/app/repositories/db.py`):** Fixed context manager yield handling so that when route-level exceptions are raised (e.g. `404 Not Found` or `402 Insufficient Funds`), `db_manager.get_connection()` closes the connection cleanly without triggering `RuntimeError: generator didn't stop after throw()`.
2. **Seed Primary Key Reset (`backend/app/database/seed.py`):** Added `RESTART IDENTITY CASCADE` on table truncations so that foreign key sequences (such as `device_id`) reset to 1 consistently across test runs.
3. **Timezone Display Localization:** Added client-side browser timezone formatting in templates so UTC database timestamps render in the user's local timezone.
4. **Role-Based Access Control (RBAC) Hardening:** Added role switcher UI, protected route gates (`/analyst` and `/audit`), and ensured customer views cannot inspect internal ML risk scores or review endpoints.

---

## Test Verification Matrix

| Test Module | Test Case | Status |
| :--- | :--- | :--- |
| `test_audit.py` | `test_audit_hash_chain_valid` | **PASSED** |
| `test_audit.py` | `test_audit_hash_chain_tamper_detection` | **PASSED** |
| `test_concurrency.py` | `test_concurrent_transfers_no_deadlock` | **PASSED** |
| `test_fraud.py` | `test_fraud_scoring_normal_transaction` | **PASSED** |
| `test_fraud.py` | `test_fraud_model_failure_failsafe_fallback` | **PASSED** |
| `test_ledger.py` | `test_successful_transfer` | **PASSED** |
| `test_ledger.py` | `test_insufficient_balance` | **PASSED** |
| `test_ledger.py` | `test_invalid_account` | **PASSED** |
| `test_ledger.py` | `test_self_transfer_rejected` | **PASSED** |
| `test_ledger.py` | `test_account_balance_reconciliation` | **PASSED** |
| `test_outbox.py` | `test_outbox_event_lifecycle` | **PASSED** |
| `test_outbox.py` | `test_outbox_retry_after_simulated_nosql_failure` | **PASSED** |
| `test_security.py` | `test_customer_role_forbidden_on_analyst_review` | **PASSED** |
| `test_security.py` | `test_customer_role_forbidden_on_audit_chain_verify` | **PASSED** |
| `test_security.py` | `test_analyst_role_permitted_on_analyst_review` | **PASSED** |
| `test_security.py` | `test_admin_role_permitted_on_audit_verify` | **PASSED** |
