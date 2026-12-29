# LedgerGuard demo and viva guide

**Opening line**
“LedgerGuard records a transfer, checks its risk and lets an analyst trace the decision back to its ledger entries. I’ll show how to tell whether money moved and how to verify the resulting balances.”

Allow eight minutes. Use demo accounts. For a read-only presentation, inspect existing transactions and alerts, skip the submit and save buttons, and use the built-in network example.

## Before the panel arrives

1. Open PowerShell at the root of the `final` checkout and start Docker Desktop in Linux container mode. The Windows launcher also checks the Python 3.11+ environment.
2. If there is no `.env`, run `Copy-Item .env.example .env` and set distinct private values for `POSTGRES_ADMIN_PASSWORD` and `LEDGER_APP_PASSWORD`. Keep existing credentials and data volumes intact.
3. Run the following commands. Skip the first if the stack is running. If the launcher is unavailable, see [Full Docker setup](../README.md#full-docker-setup).

```powershell
.\start.ps1 -Mode docker -NoBrowser
docker compose --env-file .env -f docker/docker-compose.yml ps
Invoke-RestMethod http://127.0.0.1:8000/health/ready
$headers = @{'X-User-Role' = 'admin'}
Invoke-RestMethod http://127.0.0.1:8000/api/v1/admin/status -Headers $headers
```

Check for four healthy containers, `database_mode = postgres`, `auxiliary_mode = durable`, three available stores and `model_status = LOADED`. Open [LedgerGuard](http://127.0.0.1:8000/) and [API docs](http://127.0.0.1:8000/docs). Start as **Customer**. On phones, use the menu at the top left.

If you see **Local demo mode**, stop the SQLite demo in its own terminal, start Docker Desktop and run the explicit Docker command above. SQLite lacks PostgreSQL row locks, audit triggers, selectable isolation levels and materialized views. Its in-memory destinations leave outbox events pending.

## Eight-minute walkthrough

| Time | What to show | What to explain |
|---|---|---|
| 0:00–0:45 | **Overview** → choose two active accounts. Note their balances and the combined total. | Cached balances support fast reads. Posted debit and credit entries explain changes. |
| 0:45–2:00 | **Transfer money** → choose different accounts, a valid sender device and ₹250.00. Open **Database options**. On a disposable ledger, submit once. | Read the actual receipt and transaction ID. Even a small transfer can trigger review. If it posts, the sender loses ₹250 and the recipient gains ₹250. |
| 2:00–3:00 | **Transaction history** → find the ID and select **View**. Compare a completed transfer and a decline if available. | A completed transfer has two equal and opposite entries. A decline retains an attempt record without posted entries. HTTP 201 alone cannot tell you which happened. |
| 3:00–4:00 | Switch to **Analyst** → **Fraud review** → **Inspect**. Open evidence and previous reviews. On a disposable alert, choose an analyst, add a note and select **Escalate** to keep it open. | SQL stores the decision. MongoDB evidence can arrive later. Dismissal or confirmation changes review state without automatically reversing money or unfreezing an account. |
| 4:00–5:30 | **Transaction network** → inspect a live connection, then use the example below. | An arrow points to the recipient. Links group attempts by sender, recipient and status. Node color shows peak outgoing risk in this view. |
| 5:30–6:30 | Switch to **Admin** → **Audit trail** → **Verify chain**. Filter by `account`. | Report the actual result. Each row includes its predecessor’s hash. An external checkpoint would be needed to prove that the entire tail was retained. |
| 6:30–8:00 | **System operations** → refresh health, inspect outbox counts and select **Reconcile accounts**. | Compare opening balance + credits − debits with the cached balance. Explain any unknown opening balance. The isolation chart shows historical estimates. |

### Repeatable network example

1. In **Filters**, choose **Reset**. Select **Synthetic example**. This separate data source never writes transactions.
2. Search for `101`, select **ACC-101**, then **Trace outgoing transfers**. Open the two-step result to **ACC-103**. Follow **101 → 102 → 103** in time order.
3. Choose **Patterns** → **Circular transfer · ACC-101**. The third transfer returns to 101. This is an investigation lead. It cannot establish that the same rupees returned.
4. Enable **Include declines** in **Filters** and apply. The dashed **111 → 101** attempt moves no funds. Select its link to inspect the record. Return to **Current ledger**.

The graph considers up to 1,000 recent attempts in the date range before amount and decision filters. It traces up to three strictly time-ordered completed transfers. Fan-in and fan-out require at least three distinct peers. Rapid onward movement uses a ten-minute window. For legacy data, the service can recover missing endpoints from an unambiguous balanced pair.

### Explain each decision

| Score | Decision | Effect |
|---|---|---|
| 0–49 | APPROVE | Debit and credit post together |
| 50–80 | REVIEW | Funds move and a medium alert opens |
| 81–100 | ROLLBACK | Funds stay in place, a high alert opens and the source freezes |

**Optional decline demo.** Prefer an existing decline. On a disposable seeded ledger with working model inference, a valid ₹50,000 transfer from an active account with sufficient funds raises risk to at least 85 by rule. Demonstrate this last because it freezes the source. If inference fails, the fallback is REVIEW at 65 and money can move.

## Live SQL check

Run this read-only PowerShell block from the repo root with Docker running. It compares the five latest transfers.

```powershell
@'
SELECT t.txn_id, t.status, f.decision,
       COUNT(l.entry_id) AS entries,
       COALESCE(SUM(l.amount) FILTER (WHERE l.direction = 'DEBIT'), 0) AS debits,
       COALESCE(SUM(l.amount) FILTER (WHERE l.direction = 'CREDIT'), 0) AS credits
FROM "transaction" t
LEFT JOIN fraud_result f ON f.txn_id = t.txn_id
LEFT JOIN ledger_entry l ON l.txn_id = t.txn_id
WHERE t.txn_type = 'TRANSFER'
GROUP BY t.txn_id, t.status, f.decision
ORDER BY t.txn_id DESC
LIMIT 5;
'@ | docker compose --env-file .env -f docker/docker-compose.yml exec -T postgres psql -U ledger_app_role -d ledger_db -v ON_ERROR_STOP=1
```

**Why LEFT JOIN?** An inner join would hide attempts without entries. Check for two entries as well as equal totals. Two zero totals alone cannot prove that anything posted.

## Important concepts and viva questions

| Question | Short answer | Code to open |
|---|---|---|
| How are the tables related? | A customer can own many accounts. Each ledger entry links an account to a transaction. Unique foreign keys limit a transaction to one fraud result and a result to one alert. An alert can have multiple reviews. | [Schema](../backend/app/database/schema.sql) |
| Where is ACID demonstrated? | The decision, ledger effects, fraud result and outbox event commit together. Constraints check consistency. PostgreSQL locks coordinate writers. Committed data persists in the database. | [Ledger service](../backend/app/services/ledger_service.py) |
| Why defer the balance check? | The first entry is temporarily unmatched. A deferred trigger on ledger partitions compares debit and credit totals at commit. Fixed-precision decimals avoid binary floating-point rounding in balances. | [Triggers](../backend/app/database/triggers.sql) |
| How are concurrent transfers handled? | Account IDs are locked in ascending order with FOR UPDATE. The service supports READ COMMITTED, REPEATABLE READ and SERIALIZABLE with bounded conflict retries. A shared advisory lock orders audit writes and limits write concurrency. | [DB adapter](../backend/app/repositories/db.py) |
| What if the response is lost? | Reusing the same key and payload within the same scope returns the stored result. Changed inputs with the same key produce HTTP 409. This prevents a duplicate debit on retry. | [Transfer requests](../backend/app/services/ledger_service.py) |
| Does ROLLBACK undo the SQL transaction? | It is a business decision. The app commits the decline, freeze and evidence records while skipping money movement. A database error instead rolls back the SQL transaction. | [Transfer flow](../backend/app/services/ledger_service.py) |
| Why use three stores? | PostgreSQL is authoritative. Redis tracks recent activity. MongoDB stores evidence. The outbox worker retries delivery and acknowledges success after both destinations succeed. Delivery is at least once. | [Worker](../backend/app/workers/outbox_worker.py) |
| How does the ML component work? | Isolation Forest scores unusual patterns in amount, hourly velocity, deviation from the 30-day average, UTC hour and a location-change indicator. Rules can raise the score. The score is not a fraud probability. The training script includes synthetic examples. | [Features](../backend/app/fraud/features.py) · [Scoring](../backend/app/fraud/infer.py) |
| How are reads optimized? | Account/time and transaction indexes support lookups. Ledger entries use date-range partitions with a default partition. Materialized views store precomputed summaries that can become stale. Refresh may require owner permissions. | [Indexes and views](../backend/app/database/schema.sql) |
| Does the graph predict fraud? | The service groups SQL records into directed links and tracks reachable accounts by step and time. Patterns are rule-based. Cytoscape.js renders the network locally. | [Graph service](../backend/app/services/graph_service.py) · [Renderer](../frontend/static/js/network.js) |
| Are demo roles secure login? | Users can choose their role. The server gates routes by role. Production deployment would need authenticated identity and account ownership checks. | [Role checks](../backend/app/api/security.py) |

**Closing line**
“The receipt tells us what the application decided. Ledger entries show what moved. Reconciliation checks the balances, and the audit trail lets us inspect recorded changes.”

Stop the stack without removing volumes with `docker compose --env-file .env -f docker/docker-compose.yml stop`. See [testing instructions](../README.md#tests) for isolated checks. Never run schema-reset tests on the presentation database.
