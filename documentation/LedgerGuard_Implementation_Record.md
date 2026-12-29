# LedgerGuard Implementation Record

Validation snapshot: 22 November 2026

## Verification completed

- `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider` with the explicitly confirmed disposable PostgreSQL test database — **70 passed, 0 skipped**, including PostgreSQL isolation and integration tests.
- `.\.runtime\venv\Scripts\python.exe tests\browser_smoke.py` — **12 checks passed**, covering transfer outcomes, idempotent retry, review persistence, role gating, error handling, keyboard interaction, and 360px, 768px, and 1440px layouts; no uncaught JavaScript errors.
- Isolated Docker Compose project `ledgerguard-verify-7306` — PostgreSQL, Redis, MongoDB, and backend became healthy. Admin status reported all dependencies available and the model loaded.
- PostgreSQL audit-chain verification passed (56 rows at verification); reconciliation found 15 accounts with no mismatches.
- A live transfer returned COMMITTED/APPROVE, a replay with the same idempotency key returned the same transaction, and detail showed both ledger legs.
- Redis and MongoDB outage/recovery checks retained pending outbox work and delivered it after recovery without duplicate velocity contribution. During Redis loss, admin status returned in about 4.1 seconds and reported UNAVAILABLE.
- Runtime-role attempts to mutate ledger entries and audit rows were denied by PostgreSQL.
- A legacy PostgreSQL fixture was initialized twice. Balance, ledger legs, transaction statuses, and historical audit hash were preserved; unknown opening balances and declined amounts remained unknown rather than being invented.
- Outbox tests cover malformed-event isolation, retry exhaustion, delayed retry, redelivery after the delivery/SQL-acknowledgement failure window, and a new worker instance resuming the pending item.
- `.\.runtime\venv\Scripts\python.exe benchmarking\evaluate_fraud_metrics.py --seed 123` completed on the bundled model (`if-v1.0`, scikit-learn 1.8.0). On the deliberately synthetic dataset, model-only recall was 1.0 and false-positive rate 0.0006; model-plus-rules recall was 1.0 and false-positive rate 0.0124. These are not real-world performance claims.
- The materialized-view refresh endpoint correctly reported UNAVAILABLE for the runtime role, which is not the schema owner; the response points operators to logs and owner permissions.
- `git diff --check` passed.

## Live demonstration run

- The user's Docker stack passed readiness with PostgreSQL, Redis, and MongoDB available and model `if-v1.0` loaded.
- Read-only API checks reported durable mode, no failed or pending outbox items after delivery, and a valid 220-row audit chain.
- A user-approved live transfer of INR 1.00 from account 1 to account 2 returned COMMITTED/APPROVE (risk score 31). Replaying the same idempotency key returned the same transaction; detail showed one debit and one credit. The outbox event was SENT.
- Browser dashboard, history, fraud review, audit, and operations pages loaded; the transfer form enabled after account data loaded, and no browser page errors were observed.
- This test adds one persistent demonstration transaction to the existing database. Its 15 legacy accounts still have unknown opening balances; the UI reports that honestly.

## Implementation changes

- Transfers require an idempotency key; a key replay returns the prior result and a changed payload conflicts.
- Monetary values use decimal-safe validation and accounting; transfer status, ledger entries, and outbox records are committed consistently.
- Seeded opening balances are represented and reconciliation reports unknown legacy openings instead of fabricating them.
- PostgreSQL audit, transaction, role, migration, and isolation behavior is exercised against a disposable database. Cross-dialect transaction table references use PostgreSQL's lowercase identifier folding.
- Redis velocity uses a one-hour event-time window, excludes future events, and deduplicates redelivery. Redis client's internal retries are disabled so the outbox owns bounded retry scheduling.
- Mongo writes do not silently become successful in-memory deliveries. Outbox work has per-event backoff, bounded attempts, poison-event isolation, shutdown signaling, and inspectable failure state.
- UI and API outcomes, roles, review notes, evidence availability, audit verification, admin status, and SQLite limitations are explicit. Caller-selected demonstration roles are not authentication.
- Fraud model paths and loading are validated; malformed artifacts use the review fallback, and model metadata is exposed.
- PostgreSQL test fixtures require an `_test` database name and `TEST_POSTGRES_ALLOW_RESET=YES` before dropping the test schema.
- Documentation identifies benchmark estimates and synthetic evaluation limitations.

## Remaining limitations

- The worker failure-window test simulates a stop after external delivery but before SQL acknowledgement and verifies idempotent redelivery with a new worker instance; it is not an operating-system process-kill test.
- Live integration was verified on the isolated Docker stack described above, not across multiple PostgreSQL/Redis/MongoDB versions or production infrastructure.
- Fraud metrics use deliberately separable synthetic data and do not establish production accuracy or customer impact.
- Demo roles remain caller-selected headers/cookies; this project does not provide production identity, authorization, or proof of account ownership.
- The local `.venv` used for PostgreSQL migration testing emitted a scikit-learn 1.7/1.8 artifact-version warning. The isolated runtime and evaluation used scikit-learn 1.8.0 and loaded the bundled model.
- The outbox is at-least-once, not exactly-once; stable external identifiers and Redis deduplication make repeated delivery safe.
