# LedgerGuard

An academic financial ledger with double-entry transfers, real-time fraud triage, analyst reviews, a PostgreSQL audit chain, and an asynchronous outbox.

The repair release keeps FastAPI, Jinja2, PostgreSQL, Redis, MongoDB, and Isolation Forest. The frontend now reads the same API contracts used by API clients. A recorded transfer decline is distinct from a successful transfer, even when both return HTTP 201 for a newly recorded attempt.

**Presenting this project?** Open the [eight-minute demo and viva guide](documentation/FINAL_DEMO_GUIDE.md) for the current UI, a repeatable transaction network walkthrough and a live SQL check. Earlier reports and cheat sheets describe historical versions.

## Features and transaction behavior

- Interactive account graph for analysts and administrators, with transfer details, time-ordered traces, risk filters and pattern highlighting.
- Responsive navigation, sortable network accounts and mobile transaction records.

- Exact decimal money validation and arithmetic, balanced debit/credit entries, and persisted transaction outcomes.
- Request-key replay protection for duplicate transfer submissions.
- Ordered account locks, PostgreSQL isolation options, and bounded conflict retries.
- Five-feature Isolation Forest scoring with rule overrides: APPROVE below 50, REVIEW from 50 through 80, ROLLBACK above 80.
- Completed REVIEW transfers move funds and create an alert. ROLLBACK attempts move no funds and freeze the source account.
- Missing or failed models produce REVIEW with score 65. This is an explicit fallback, not a trained prediction.
- Analyst notes and decisions persist. Escalation keeps an alert open; false positives dismiss it; confirmed fraud closes it as reviewed.
- Reconciliation compares opening balance plus posted movement with cached balance. Unknown legacy opening balances remain visibly unresolved.
- Durable outbox delivery retries with backoff. Events become SENT only after the configured Redis and MongoDB writes succeed.
- PostgreSQL audit verification checks stored row contents and predecessor links.

Demo roles are selected by the caller. They demonstrate role gating; they are **not authentication or proof of account ownership**. Review decisions do not reverse money or automatically unfreeze accounts.

## Architecture

    Jinja2 pages + shared JavaScript
                  |
             FastAPI /api/v1
                  |
       Ledger, fraud, audit, review services
                  |
       PostgreSQL transaction + outbox
                  |
        Background worker -> Redis + MongoDB

SQL stores authoritative transfer context and risk results. Redis stores event-time velocity; SQL feature extraction avoids understating velocity when outbox delivery is delayed. MongoDB supplies asynchronously delivered evidence documents. The audit chain is serialized; application writes use a shared advisory lock before row locks to preserve ordering. This correctness choice limits concurrent write throughput.

| Directory | Responsibility |
|---|---|
| backend/app/api | HTTP contracts and demo-role policy |
| backend/app/services | Transfer execution, reconciliation, audit verification, read models |
| backend/app/repositories | Explicit database, Redis, and MongoDB adapters |
| backend/app/database | Schema, additive migration, permissions, safe seed and management CLI |
| backend/app/fraud | Feature extraction, model training, scoring |
| backend/app/workers | Durable outbox delivery |
| frontend | Responsive Jinja2 screens, shared JavaScript, CSS |
| tests | Isolated regression tests and optional browser/PostgreSQL checks |
| benchmarking | Explicit demonstrations and synthetic evaluation |
| documentation | PRD, implementation record, historical academic deliverables |

## Choose a database mode

| Mode | Use | Limits |
|---|---|---|
| PostgreSQL + durable Redis/MongoDB | Full DBMS demonstration | Requires all three services and the schema migration |
| SQLite + memory auxiliaries | Local UI/API demonstration | No PostgreSQL row locks, isolation levels, partitioning, materialized views, or trigger-based audit guarantees |

The API never switches databases on a connection failure. The separate Windows launcher chooses a demo mode before starting the API and can initialize or seed an empty demo. Readiness failures appear as errors rather than fabricated empty data.

## Quick start (single command)

Open PowerShell in the repository root. The launcher checks Python 3.11+ even when Docker is selected. For a fresh Docker checkout, copy `.env.example` to `.env` and set separate `POSTGRES_ADMIN_PASSWORD` and `LEDGER_APP_PASSWORD` values first. Keep existing credentials if you have a database volume. Then run

    .\start.ps1

In automatic mode the launcher checks Docker before starting the app.

- **Docker detected** → builds images, starts all four containers (PostgreSQL 15, Redis 7, MongoDB 6, FastAPI backend), waits for health checks, seeds demo data if the database is empty, and opens the browser.
- **Docker not running** → creates the Python venv if needed, installs dependencies, initialises a fresh SQLite database, seeds demo data, starts the FastAPI server, and opens the browser.

Additional flags:

| Flag | Effect |
|---|---|
| `.\start.ps1 -Mode docker` | Force Docker mode (errors if Docker is not running) |
| `.\start.ps1 -Mode sqlite` | Force local SQLite demo (no Docker required) |
| `.\start.ps1 -NoBrowser` | Skip opening the browser automatically |
| `.\start.ps1 -Stop` | Tear down the Docker stack |

## Manual Windows setup (optional)

Use Python 3.11 or newer. From the repository root:

    py -3.11 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt

If an old virtual environment points to a missing Python installation, create a new environment in a different directory rather than deleting user files. The implementation session's private .runtime directory is machine-local and is not required by the project.

For a new local demonstration, set these variables in the same PowerShell session:

    $env:DATABASE_MODE = "sqlite"
    $env:AUXILIARY_MODE = "memory"
    $env:SQLITE_PATH = ".test-artifacts/demo.db"
    $env:START_WORKER = "false"
    .\.venv\Scripts\python.exe -m backend.app.database.manage init
    .\.venv\Scripts\python.exe -m backend.app.database.manage seed
    .\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

Use a new database path for a fresh demo. The seed command refuses existing customer data. Initialization is additive and does not rewrite historical statuses, balances, or hashes.

Open:

- Application: http://127.0.0.1:8000
- API reference: http://127.0.0.1:8000/docs
- Readiness: http://127.0.0.1:8000/health/ready
- Process liveness: http://127.0.0.1:8000/health/live

In memory mode, outbox events remain pending; the application never presents in-memory writes as durable delivery. Alerts still show authoritative SQL context when MongoDB evidence is unavailable.

## Full Docker setup

Docker Desktop with Linux containers and Docker Compose is required.

1. Create a root .env from .env.example if you do not already have one.
2. Set POSTGRES_ADMIN_PASSWORD and LEDGER_APP_PASSWORD to separate local values.
3. Run from the repository root:

       docker compose --env-file .env -f docker/docker-compose.yml up --build -d
       docker compose --env-file .env -f docker/docker-compose.yml ps

4. For a newly initialized empty database only, create demo data:

       docker compose --env-file .env -f docker/docker-compose.yml exec backend python -m backend.app.database.manage seed

The PostgreSQL owner is ledger_owner for new volumes. The application connects as ledger_app_role. Schema and trigger installation run under the owner; the application role cannot update or delete audit records or posted ledger entries. Materialized-view refresh requires owner privileges and reports an unavailable maintenance operation when the runtime role lacks them.

The Compose stack binds exposed ports to loopback. Database volumes persist across ordinary restarts. Redis AOF is enabled. Do not use volume removal as a repair or migration procedure.

### Existing PostgreSQL databases and volumes

Initialization scripts run only when the PostgreSQL data directory is empty. They do not automatically migrate an existing volume. Preserve its current owner and credentials: older project volumes may use ledger_user rather than ledger_owner.

Before migration, create a database backup and test the procedure on a copy. Under the current schema owner, apply in order:

1. backend/app/database/schema.sql
2. backend/app/database/migrations/001_repair.sql
3. backend/app/database/triggers.sql
4. Create the ledger_app_role login with a configured password if absent.
5. backend/app/database/permissions.sql

The new-volume Docker init script contains the parameterized runtime-role creation example. Never paste a real password into a committed SQL file. The management CLI's init action applies the first three files using its configured connection; it therefore requires owner credentials. Restore the restricted application's credentials after maintenance.

Run the read-only inspection command after migration:

    python -m backend.app.database.manage inspect

Existing PENDING records and unknown opening balances are reported, not silently reclassified. Resolve ambiguous historical data using source evidence and an explicit repair policy. Do not recompute historical hashes to make verification pass.

## API examples

Amounts are serialized as fixed two-decimal strings. A transfer request accepts valid source/destination accounts, an optional source-customer device, an optional merchant, and an isolation level.

    POST /api/v1/transactions
    Content-Type: application/json
    X-User-Role: customer
    Idempotency-Key: demo-request-0001

    {
      "source_account_id": 1,
      "destination_account_id": 2,
      "amount": "250.00",
      "device_id": 1,
      "isolation_level": "READ COMMITTED"
    }

HTTP 201 means a transfer attempt was recorded. Inspect status and decision:

| status | decision | Meaning |
|---|---|---|
| COMMITTED | APPROVE | Funds moved |
| COMMITTED | REVIEW | Funds moved and an alert was created |
| ROLLED_BACK | ROLLBACK | Funds did not move; source account was frozen |

The `Idempotency-Key` header is required for every transfer request. Retry an uncertain transfer with the same key and identical payload. Reusing a key with different data returns 409. The browser supplies a key automatically.

Useful endpoints include /accounts, /transactions, /transactions/{id}, /fraud/alerts, /fraud/alerts/{id}/review, /audit/verify/chain, /accounts/reconcile/all, /admin/status, and /admin/outbox/status. Analyst/admin endpoints enforce the demo-role policy. Interactive API documentation lists parameter constraints.

### Transaction network

Select **Analyst** or **Admin** and open `/ui/network`. The graph groups transfers into directed links. Dashed declines are optional and excluded from posted totals and tracing. Switch to **Synthetic example** to rehearse patterns without writing data. The graph processes up to 1,000 recent attempts within the date selection and traces up to three steps. The endpoints under `/api/v1/graph` are `/network`, `/account/{account_id}`, `/trace/{account_id}` and `/patterns`.

## Tests

The default suite creates temporary SQLite databases, temporary model paths, and isolated in-memory auxiliary state. It does not reseed the configured application database or replace the shipped model.

    python -m pip install -r requirements-dev.txt
    python -m pytest -q -p no:cacheprovider

PostgreSQL tests are marked postgres and require a separately created disposable database. Their fixtures reset the public schema in that database. A name ending in _test is required, but the name alone is not proof that data is disposable.

    $env:TEST_POSTGRES_DB = "ledgerguard_test"
    $env:TEST_POSTGRES_HOST = "127.0.0.1"
    $env:TEST_POSTGRES_PORT = "5432"
    $env:TEST_POSTGRES_USER = "postgres"
    $env:TEST_POSTGRES_PASSWORD = "<password for disposable test server>"
    $env:TEST_POSTGRES_ALLOW_RESET = "YES"
    python -m pytest -q -m postgres -p no:cacheprovider

The explicit reset confirmation is required because the PostgreSQL fixtures drop the target database's `public` schema. Set it only after confirming the database is disposable. Use only test-server credentials. Missing service checks are skips, not proof that PostgreSQL guarantees passed. Browser verification and exact executed results are recorded in [documentation/LedgerGuard_Implementation_Record.md](./documentation/LedgerGuard_Implementation_Record.md).

## Demonstrations and evaluation

The concurrency script posts two real transfers, checks every outcome, and verifies balances, four ledger legs, reconciliation, and audit integrity. It refuses ordinary database names and never resets balances. Configure a disposable seeded PostgreSQL database ending in _test or _demo, then run:

    python benchmarking/demo_concurrency.py --confirm-disposable --isolation "READ COMMITTED"

This is a concurrency correctness demonstration, not a throughput benchmark. It can fail if the actual fraud engine declines an attempt; do not suppress that result.

Evaluate a loadable trained model on explicitly synthetic data:

    python benchmarking/evaluate_fraud_metrics.py --seed 123 --output .test-artifacts/fraud-evaluation.json

The evaluation reports both model-only and model-plus-rule metrics, dataset parameters, model hash, and library version. It refuses to report model metrics if inference falls back. The generator is intentionally simple; its scores do not establish real-world fraud performance. No historical report is overwritten unless you explicitly choose its path.

The UI's isolation chart contains labeled historical illustrative estimates. It is not a live measurement. Historical benchmark documents and academic reports are retained for reference and may describe an older implementation.

## Known limits

- SQLite demonstrates supported workflows only; use PostgreSQL tests for database-level concurrency and audit guarantees.
- Caller-selected roles do not provide production authentication or customer ownership isolation.
- An unanchored audit hash chain detects internal edits and broken links but cannot prove removal of its entire tail.
- The audit serialization strategy favors correctness over concurrent write throughput.
- Cross-store delivery is at least once. External writes must remain idempotent; no distributed exactly-once claim is made.
- Memory-mode evidence is not durable and is not acknowledged as SENT.
- Existing records without trustworthy opening-balance or transfer context remain unresolved instead of receiving invented values.
- Automatic unfreeze, compensating financial reversals, live throughput benchmarking, and payment-provider integration are outside this release.
- The installed model may be incompatible with a different scikit-learn version; the admin status shows fallback explicitly. Train and evaluate a new artifact at an explicit path before replacing it.

The repair requirements and acceptance scenarios are in documentation/LedgerGuard_Repair_PRD.md. Refer to the implementation record for completed checks, remaining gaps, and future work.
