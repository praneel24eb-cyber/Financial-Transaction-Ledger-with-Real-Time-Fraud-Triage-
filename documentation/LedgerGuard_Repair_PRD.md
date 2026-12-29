# LedgerGuard Repair and UI Reconstruction PRD

Date: 21 November 2026

Version: 1.0

Status: Core repair implementation complete for the documented demonstration scope; verification and remaining limitations are recorded in the [implementation record](./LedgerGuard_Implementation_Record.md).

Project: Financial Transaction Ledger with Real-Time Fraud Triage

## Purpose and intended outcome

Repair LedgerGuard so that its frontend, APIs, ledger, fraud decisions, audit trail, and background synchronization behave consistently. Reconstruct the interface around complete customer, analyst, and administrator workflows while preserving the existing academic DBMS implementation.

The primary outcome is a demonstrable application in which the displayed result matches persisted data. A declined transfer must never appear approved, a failed API call must never appear successful, and an unavailable database must never appear to be an empty healthy database.

This PRD is the implementation and acceptance reference. It records source-review findings and planned criteria; it does not certify behavior beyond the checks listed in the [implementation record](./LedgerGuard_Implementation_Record.md). Do not reseed existing data, rewrite historical audit records, or deploy the application as part of repairs without explicit authorization.

## Scope and preservation requirements

Retain:

- FastAPI, Pydantic, Jinja2, HTML, CSS, JavaScript, and the existing Python package structure.
- PostgreSQL as the authoritative database for the full DBMS demonstration.
- Double-entry transfers, account state validation, ordered account locking, transaction isolation options, and bounded retries.
- Isolation Forest, the existing five-feature input shape, and APPROVE / REVIEW / ROLLBACK thresholds.
- PostgreSQL audit triggers, SHA-256 chaining, and the transactional outbox architecture.
- Redis velocity tracking, MongoDB evidence storage, Docker Compose, and academic documentation.
- Existing user files, local edits, database contents, and model artifact until a deliberate migration or model replacement is required.

Reconstruction means repairing module boundaries, shared UI behavior, screen layouts, and contracts. It does not require a React rewrite, microservices, a new ML algorithm, payment-provider integration, or a new cloud deployment. Payment, withdrawal, and deposit workflows beyond the current transfer use case are outside this repair release.

The existing role switcher remains an explicitly labeled academic demonstration. Real login, identity verification, and customer ownership authorization are a separate production-hardening project; this release must not describe a caller-selected role as secure authentication.

## Users and essential journeys

| User | Required journey | Success condition |
|---|---|---|
| Customer demo role | Choose accounts, submit a transfer, inspect result and history | Amount, balances, outcome, and transaction ID match persisted records |
| Analyst demo role | Filter alerts, inspect evidence, record a decision and notes | Review survives reload; queue and detail status agree |
| Administrator demo role | Inspect service status, verify audit chain, reconcile accounts, inspect outbox and reports | Every action has a real result, a useful error, or an explicit unsupported state |
| Student or evaluator | Run the stack, reproduce scenarios, inspect DBMS guarantees | Setup instructions and demonstrations match the implementation |

## Source review findings

P0 blocks trustworthy transaction or data-integrity behavior. P1 blocks a complete workflow or reliable operation. P2 concerns presentation, reporting, and maintainability. Findings below are visible in source; their actual impact must be reproduced with isolated fixtures during implementation.

| ID | Priority | Finding and source | Required correction |
|---|---|---|---|
| B01 | P0 | `services/ledger_service.py` inserts successful transfers as PENDING and returns COMMITTED without updating the stored status | Persist the terminal status inside the same transaction before commit |
| B02 | P0 | `templates/transfer.html` and `templates/index.html` treat any successful HTTP response other than REVIEW as approval, including ROLLBACK | Render business outcome from status and decision, independently of HTTP success |
| B03 | P0 | Ledger arithmetic and API money fields use float despite PostgreSQL DECIMAL storage | Use Decimal for monetary validation and arithmetic; define exact JSON serialization |
| B04 | P0 | `database/seed.py` inserts historical ledger movements without adjusting the generated account balances; opening balances are not represented in reconciliation | Introduce explicit opening-balance accounting and seed internally consistent histories |
| B05 | P0 | `reconcile_balances()` reports cached balance and net movement without computing a discrepancy or verdict | Return expected balance, difference, and reconciliation status, accounting for opening balances |
| B06 | P1 | UI roles come from cookies while API roles come from headers; several sensitive read endpoints lack role checks | Establish one documented demo-role resolution policy and enforce the access matrix in UI and API |
| B07 | P1 | `templates/benchmarks.html` omits the admin header and reports success without checking HTTP status; its load button only processes outbox events | Wire the actual action accurately, authorize it, and handle non-2xx responses |
| B08 | P1 | `templates/history.html` expects APPROVED / APPROVED_UNDER_REVIEW rather than database statuses; clearing its account filter produces `account_id=` | Use canonical status mapping and omit empty query parameters |
| B09 | P1 | Transfer model version is returned by the service but absent from `TransferResponse`; ledger entries default to an empty list | Make the declared response match the actual payload and remove misleading defaults or populate them |
| B10 | P1 | High-risk demo sends device ID 999, which can violate PostgreSQL foreign keys; device/customer ownership is unchecked | Use valid seeded scenarios and validate supplied device and merchant references |
| B11 | P1 | Fraud review notes are sent by the UI but are absent from validation and storage; all decisions mark alerts REVIEWED | Persist notes and implement explicit review transitions with concurrency protection |
| B12 | P1 | Alert data depends on MongoDB evidence for context; seeded alerts have no corresponding outbox evidence; blocked transaction amounts appear as zero in the ticker | Supply authoritative context from SQL and show evidence availability separately |
| B13 | P1 | SQLite fallback leaves unsupported SQL such as SKIP LOCKED and JSON casts; its audit schema uses `log_id` rather than `audit_id`; PostgreSQL triggers and constraints are absent | Make database modes explicit, implement supported SQLite operations directly, and disable unsupported guarantees visibly |
| B14 | P0 | Mongo repository write exceptions can be replaced by in-memory success, allowing the worker to mark an event SENT without durable MongoDB delivery | Distinguish durable delivery from demo fallback and propagate delivery failure to the worker |
| B15 | P1 | Worker writes a 600-second velocity counter while features request 3600 seconds; Redis uses one key and a fixed expiry | Define one-hour velocity semantics consistently, including event time and delayed delivery |
| B16 | P1 | Redis fallback dictionaries are only initialized on initial connection failure; failure after a successful connection can access missing attributes | Initialize fallback state consistently and test dependency loss and recovery |
| B17 | P1 | Redis deduplication and increment are separate operations; in-memory processed transaction IDs never expire | Make counting idempotent across partial failure and retries, with bounded retention |
| B18 | P1 | Mongo upserts mutate the same evidence dictionary, so in-memory alert and transaction records can share a changed `_id` | Store independent documents with stable identifiers |
| B19 | P1 | Outbox retries occur on polling without per-event backoff scheduling; JSON decoding can fail the whole batch; worker lacks a shutdown signal | Add due times, isolated event failure handling, bounded retries, and lifecycle management |
| B20 | P1 | Audit table filtering uppercases names although SQL trigger table names are lower-case; browser demo state can override a valid verification response | Normalize filtering and separate illustrative tampering from actual verification |
| B21 | P1 | The restricted audit role exists, but the default application connection uses `ledger_user`; operational grants allow ledger updates | Separate schema-owner and runtime roles and verify enforced mutation restrictions |
| B22 | P1 | Model loads on import before startup seeding/training; newly trained artifacts are not explicitly reloaded; configured paths can be overridden by the bundled file | Make model lifecycle and configured path precedence explicit |
| B23 | P1 | Startup swallows initialization errors; page handlers translate SQL errors into empty data; tests reseed configured databases and retrain the model | Surface readiness failures and isolate test databases, stores, and model paths |
| B24 | P1 | `pgbench_scripts/transfer.sql` uses `lastval()` across inserts and audit-trigger sequence changes | Capture the transaction ID explicitly and use valid distinct accounts |
| B25 | P2 | Benchmark values are fixed estimates, model evaluation uses synthetic data, and several documentation claims differ from code | Label provenance, regenerate only measured results, and align documentation with tested behavior |
| B26 | P2 | Inline scripts duplicate fetch/error/status logic; some messages are interpolated into HTML; labels and responsive behavior are inconsistent | Introduce shared safe rendering, API helpers, accessible components, and responsive layouts |

Also investigate with PostgreSQL tests: the partitioned-ledger constraint trigger's supported behavior; concurrent audit-chain correctness at each isolation level; interactions between account locks and the global audit advisory lock; schema initialization rollback behavior; and materialized-view refresh rollback reporting. These are investigation targets, not runtime-confirmed failures.

## Target architecture

Keep the existing layers and make their responsibilities explicit:

```text
Jinja2 pages and shared JavaScript
              |
       FastAPI /api/v1 routes
       validation and demo-role policy
              |
   Ledger / Fraud / Audit / Review services
              |
   PostgreSQL transaction and outbox record
              |
   Background dispatcher -> Redis / MongoDB
```

API routes and page handlers should reuse application services or query functions. Page handlers should not call decorated route functions directly. Templates must not invent business outcomes or replace missing evidence with fabricated values.

The local SQLite mode is a limited demonstration mode, selected explicitly through configuration. It must not silently activate after PostgreSQL authentication or connectivity errors. Basic supported workflows need genuine local persistence; PostgreSQL isolation, partitioning, materialized views, and cryptographic trigger guarantees must be marked unavailable unless separately implemented and tested.

## Functional requirements

### Transaction contract and accounting

FR01. Preserve the existing database transaction states PENDING, COMMITTED, and ROLLED_BACK. Persist COMMITTED for every completed transfer before returning success. Use fraud decision as a separate field.

| Persisted status | Decision | Customer display | Monetary effect |
|---|---|---|---|
| COMMITTED | APPROVE | Transfer completed | Debit and credit posted |
| COMMITTED | REVIEW | Transfer completed and flagged for review | Debit and credit posted |
| ROLLED_BACK | ROLLBACK | Transfer declined | No ledger movement; source freeze persists |
| PENDING | Unresolved | Processing | Never claim completion |

FR02. Preserve the current HTTP 201 contract for a newly recorded transfer attempt, including a recorded fraud decline. The frontend must branch on the body outcome. Invalid requests and unavailable dependencies use appropriate non-2xx errors; they must not be rendered as fraud decisions.

FR03. Validate positive IDs, distinct accounts, finite positive amounts, the database amount limit, and at most two decimal places. Reject excess precision rather than silently rounding. Retain Decimal until the ML feature boundary; serialize monetary values as fixed two-decimal strings and update all consumers together.

FR04. Validate account availability, funds, and supplied references before writes. A selected device must belong to the source customer's demo context. Omitted devices must remain explicitly unknown instead of silently becoming device 1.

FR05. Preserve atomic debit/credit posting, balance updates, fraud records, alert creation, and outbox insertion. Use one logical transaction; return sanitized errors and retain diagnostic details in logs.

FR06. Add a transfer idempotency key scoped to the demo actor and request. Repeating an identical request returns the original result; reusing its key with different input returns a conflict. A connection timeout after commit must not cause a second debit when the client retries. Database uniqueness must arbitrate concurrent duplicates.

FR07. Persist sufficient transfer context in SQL to display the requested amount and accounts for declined attempts that have no ledger legs. Legacy rows with unrecoverable context must display “Unavailable,” not zero or invented details.

FR08. Define opening balance plus signed ledger movement as expected balance. Reconciliation returns cached balance, expected balance, discrepancy, and a verdict. Existing ambiguous balances must be reported for review rather than automatically adjusted to make reconciliation pass.

### Frontend reconstruction

FR09. Retain LedgerGuard branding and the dark visual direction. Rebuild common navigation, typography, spacing, cards, forms, tables, status badges, and feedback states as a consistent responsive system. Use visible labels, keyboard focus, semantic buttons, accessible error messages, and readable contrast. At 360px, 768px, and desktop widths, forms and navigation remain usable; wide tables scroll within their containers.

| Screen | Planned behavior |
|---|---|
| Dashboard | Live account totals, recent attempts, role-appropriate summary cards, and explicit stale/unavailable data states |
| Transfer | Valid account/device choices, amount validation, pending state, duplicate-submit prevention, and distinct completed/reviewed/declined/error receipts |
| History | Server-side account/status/date filters and pagination; transaction detail fetched from the API; distinguish attempt history from posted ledger entries |
| Fraud alerts | Severity/status filters, authoritative transaction context, evidence availability, analyst selection, persisted notes, and clear review outcomes |
| Audit | Filterable real audit records; verification progress; valid, tampered, unavailable, and request-failed states kept distinct |
| Admin and benchmarks | Actual dependency/outbox status, reconciliation, view refresh, and clearly labeled saved benchmark reports |

FR10. Move shared API access and status formatting into a small static JavaScript module. It must attach demo-role context consistently, parse validation failures, check HTTP status, expose timeouts, and restore controls after failure. Do not automatically retry monetary mutations without their idempotency key.

FR11. Refresh affected balances, status, and history after mutations. Pause or back off polling on repeated failures and distinguish stale data from empty data. Display timezone-aware timestamps consistently.

FR12. Use text-safe DOM APIs for user/API-provided strings. Avoid interpolating error messages, notes, customer names, or evidence into raw HTML or inline JavaScript. Use Jinja serialization where structured data is embedded.

FR13. Replace the mislabeled “Simulate Concurrent Load” action with the actual outbox-processing action. Keep the concurrency demonstration as a separate measured test on isolated fixtures. Any visual audit illustration must be explicitly labeled and must never change the real verification result.

### Access and analyst review

FR14. Centralize demo-role resolution, validation, and the access matrix. Header context may support API clients; the browser must use the same policy. Invalid roles are rejected consistently. The role switcher must identify itself as a demo control.

| Operation | Customer | Analyst | Admin |
|---|---|---|---|
| Demo account lookup, transfers, own selected demo history | Yes | Yes | Yes |
| Fraud alerts, evidence, analyst review | No | Yes | Yes |
| Audit records and verification | No | No | Yes |
| Reconciliation, outbox administration, view refresh, benchmarks | No | No | Yes |
| Seed/reset existing data | No | No | Explicit destructive demo operation only |

The selected demo customer/account is a presentation context, not proof of identity. Do not claim real ownership isolation until authenticated identities are implemented.

FR15. Persist analyst notes, analyst ID, decision, and review time. Lock or conditionally update the alert so simultaneous terminal reviews cannot both succeed. FALSE_POSITIVE dismisses the alert, CONFIRM_FRAUD closes it as reviewed, and ESCALATE records the review while keeping it open for further action. Explain these semantics in the UI.

FR16. Analyst decisions do not automatically reverse money movement or unfreeze accounts. Such actions require a separate explicit, audited policy. A review must not quietly create a financial reversal.

### Databases and background synchronization

FR17. Add explicit database mode, data-path, startup-seed, model-path, and test-isolation configuration. Separate readiness from process liveness. PostgreSQL mode must report unavailable PostgreSQL instead of changing the source of truth.

FR18. Implement supported SQLite behavior through explicit repository branches rather than expanding fragile SQL regex replacements. Enable and test appropriate local foreign keys and transactions; report unsupported admin operations clearly.

FR19. In the full stack, OUTBOX.SENT means all required durable destinations acknowledged the event. Dependency failures must retain a retryable record or exhaust into FAILED. Add next-attempt time and a sanitized last error. Malformed events must not prevent unrelated valid events from being processed.

FR20. Preserve safe multi-worker claiming and bounded attempts. Add per-event exponential backoff, graceful worker shutdown, recovery after service restoration, and tests for crashes between external delivery and SQL acknowledgement. Do not claim exactly-once cross-database delivery.

FR21. Define velocity as distinct submitted transfer attempts per source account in the preceding hour, including recorded fraud declines. Use event time and transaction IDs so delayed delivery does not make old events appear new. Use atomic Redis operations for deduplication/counting. Account for outbox lag in risk extraction through authoritative SQL or a documented conservative fallback; missing Redis must not silently become zero activity.

FR22. Preserve stable Mongo identifiers and avoid mutating caller dictionaries. Evidence may arrive later than the SQL alert; render its pending/unavailable state and retain the SQL context.

### Audit and fraud engine

FR23. Preserve existing audit records and hash interpretation. Verify both row contents and predecessor links. Normalize table filters, test concurrent appends, and document the limit that an unanchored hash chain alone cannot prove removal of the entire tail. Never repair a chain by rewriting historical hashes.

FR24. Separate privileged schema setup from runtime credentials. Verify append-only audit enforcement and ledger mutation policy under the actual runtime role. Include partition permissions and administrative maintenance paths in PostgreSQL tests.

FR25. Preserve the Isolation Forest input order and thresholds: below 50 approves, 50 through 80 reviews, above 80 declines. Preserve the existing REVIEW fallback with risk 65 when model loading or inference fails. Do not advertise an inference timeout unless it is implemented and tested.

FR26. Respect the configured model path, explicitly reload successful training output, and expose actual loaded version/fallback state to administrators. Keep synthetic evaluation separate from claims about real fraud performance. Record dataset generation, model version, rule overrides, seeds, and sample counts with evaluation output.

## API contract plan

Keep existing `/api/v1` resource paths where feasible. Add fields compatibly where possible; update UI and tests in the same change when monetary serialization changes.

| Contract | Planned change |
|---|---|
| `POST /transactions` | Canonical persisted status, decision, model version, exact amounts/balances, idempotency key support; consistent error body |
| `GET /transactions` and `GET /transactions/{txn_id}` | Correct context for all attempts; fraud decision distinct from transaction status; pagination and filters |
| `GET /transactions/account/{account_id}` | Validated pagination and account filtering; consistent posted-entry semantics |
| `GET /accounts/.../reconcile` | Admin authorization and explicit expected balance/discrepancy/verdict |
| `GET /fraud/alerts` and review POST | Analyst authorization; SQL context; evidence state; persisted notes and review transitions |
| `GET /audit/{table_name}` and `/audit/verify/chain` | Consistent filters, authorization, actual verification, and explicit unsupported/error responses |
| Existing admin endpoints | Correct authorization, truthful action names and results, durable outbox status |
| New liveness/readiness endpoints | Minimal public readiness; detailed dependency/model information available to administrators |
| Supporting device/merchant reads | Valid options for the source account; eliminate magic demo IDs |

Define and test JSON examples in the OpenAPI schemas before rebuilding consumers. The user-facing error body must contain a usable message without leaking SQL, credentials, or raw exception traces.

## Migration and data protection

1. Record the working-tree baseline and preserve existing edits. At PRD creation, local changes already exist in `backend/app/main.py`, `benchmarking/demo_concurrency.py`, and `docker/Dockerfile`, plus untracked documentation.
2. Make schema changes through versioned, repeatable migrations rather than startup table resets. Add only required columns/tables, such as request idempotency, transfer context, opening balances, review notes, and retry scheduling metadata.
3. Prepare a backup and dry-run report before applying migrations to user data. Use an isolated database for implementation and validation.
4. Do not blanket-convert historical PENDING rows to COMMITTED. Classify candidates using balanced ledger legs and related records; flag ambiguous rows for review.
5. Do not infer a trustworthy historical opening balance solely by subtracting existing movements from current balance. That would hide existing discrepancies. Mark unknown provenance explicitly.
6. Preserve legacy audit verification semantics. Any future hash format must be versioned rather than retroactively applied.
7. Make seeding opt-in and internally consistent. Existing-data reset stays an explicit destructive action. Training during tests must write only to a temporary artifact.

## Implementation order and affected areas

| Phase | Work | Principal files | Exit condition |
|---|---|---|---|
| 1 | Safe test harness and configuration | `tests/conftest.py`, `config.py`, repositories, test configuration | Tests cannot touch normal databases or overwrite the shipped model |
| 2 | Contracts and ledger integrity | `models/schemas.py`, `services/ledger_service.py`, transaction/account APIs, schema/migrations | All three fraud outcomes agree across SQL, API, and accounting tests |
| 3 | DB modes, worker, audit, and model lifecycle | repositories, worker, SQL triggers, audit service, fraud modules, startup | Full-stack failure/retry tests pass; local limits are explicit |
| 4 | UI foundation and end-to-end screens | `frontend/templates/`, `frontend/static/css/style.css`, shared static JS, page/query handlers | Every visible action has an implemented API path and truthful feedback |
| 5 | Review and administration workflows | fraud/security/admin APIs, review storage, alert/audit/admin templates | Role matrix and persisted review/admin outcomes pass |
| 6 | Integration verification and documentation | `tests/`, benchmarking, Docker configuration, README and demo documents | Reproducible verified demo and an accurate limitations list |

Phases may overlap when dependencies allow, but accounting correctness and test isolation precede visual reconstruction. Avoid new dependencies unless required by a specific implementation or verification need.

## Acceptance and verification plan

Tests must run against a disposable PostgreSQL database, isolated Redis namespace/database, isolated MongoDB database, and temporary model path. Unit tests must not depend on live services. PostgreSQL tests may skip only with a clear missing-service reason; skipped tests do not count as passing verification.

| ID | Scenario | Required result |
|---|---|---|
| A01 | Normal transfer | Exactly two equal ledger legs; correct balances; stored and returned COMMITTED; UI completed state |
| A02 | REVIEW transfer | Money moves once; one alert exists; UI clearly states completed with review |
| A03 | ROLLBACK transfer | No money movement; source frozen; rejection and alert persist; UI declined state |
| A04 | Invalid IDs, insufficient funds, frozen account, self-transfer, invalid precision | Correct errors; no partial writes or misleading approval |
| A05 | Duplicate click, replay, and timeout after commit | One financial effect; same key returns same result; changed payload conflicts |
| A06 | History and detail reload | Status, decision, amount, filters, and balances remain consistent after refresh |
| A07 | Valid and deliberately inconsistent balances | Reconciliation passes valid fixtures and reports exact discrepancies in altered fixtures |
| A08 | Concurrent opposing transfers and audit appends | Check every result, expected ledger count, conserved balances, retry bounds, and valid audit chain |
| A09 | Each isolation level | Verify results under actual PostgreSQL isolation; do not accept SQLite tests as equivalent |
| A10 | Role matrix through UI and direct API | Permitted actions work; forbidden actions fail consistently; unknown roles rejected |
| A11 | Reviews with notes, reload, and simultaneous submissions | Notes persist; transition rules hold; conflicting terminal reviews are rejected |
| A12 | Redis/Mongo unavailable before startup and after connection | Visible degraded state; no false durable delivery; safe retry and recovery |
| A13 | Outbox redelivery, malformed payload, retry exhaustion, restart | No duplicate velocity contribution; valid events progress; failed events are inspectable |
| A14 | Audit intact/tampered fixtures and unavailable backend | Actual verification distinguishes all states; visual demo cannot override the answer |
| A15 | Missing/corrupt model and successful model reload | REVIEW fallback is reliable; actual active version is reported; model artifact remains protected |
| A16 | Local SQLite mode | Supported workflows pass; unsupported PostgreSQL features are clearly unavailable |
| A17 | Browser layout and keyboard checks | Critical flows usable at mobile/tablet/desktop widths; no uncaught browser errors |
| A18 | API timeout, 403, 422, 500, stale data, and empty dataset | Controls recover; useful error/empty states; no fabricated zeros or success |
| A19 | Database migration on a copied fixture | No unexplained row loss; legacy context and audit records preserved; ambiguous data reported |
| A20 | Benchmarks and documentation | Real run metadata for measurements; estimates and synthetic evaluation labeled accurately |

Use API integration tests and browser automation where the environment supports them. Rendered-template checks alone do not verify browser behavior. Report exact commands and pass/fail/skip counts in the implementation handoff. Verify Docker behavior only when the services are available; do not declare the full system verified from mocked tests.

## Completion criteria and future continuation

The repair release is complete when all P0 findings and required user journeys meet their acceptance criteria, P1 findings are fixed or explicitly recorded as unresolved blockers, and the full-stack tests establish the core PostgreSQL guarantees. Any unexecuted browser or infrastructure checks must remain visible in the handoff.

Deliverables are repaired source files, migrations, isolated regression tests, accurate setup instructions, updated demo guidance, and a brief implementation record linking each finding to its fix and validation. Keep this PRD updated with meaningful scope changes; do not mark a phase complete merely because its files were edited.

Core implementation and verification are complete for the documented demonstration scope. The implementation record lists the exact test results, infrastructure exercised, and remaining non-production limitations. Do not interpret caller-selected demo roles or synthetic fraud metrics as production guarantees.
