# 🚀 DBMS Final Evaluation Demo Cheat Sheet
**Project:** Financial Transaction Ledger with Real-Time Fraud Triage

**Stack:** PostgreSQL 15+, Redis 7, MongoDB 6, FastAPI (Python 3.11), Docker

---

## 🛠️ Phase 0: Pre-Demo Setup & Health Check

### 1. Start all Docker containers
```powershell
docker compose -f docker/docker-compose.yml up -d
```

### 2. Verify all 4 containers are running and healthy
```powershell
docker compose -f docker/docker-compose.yml ps
```
*(Check that `dbms_postgres` and `dbms_redis` show `(healthy)`).*

### 3. Open Browser Tabs
- **Web Dashboard:** `http://localhost:8000/`
- **Swagger Interactive API:** `http://localhost:8000/docs`

---

## 🎭 ACT 1: Role-Based Access Control (RBAC) & Fraud Gating
*Objective: Prove that internal ML scores and fraud tools are completely invisible to regular customers.*

### 1. In Browser (UI)
1. In the top-right role dropdown, select **`Customer`**.
2. Point out:
   - **Fraud Alerts** tab is **hidden**.
   - Audit trail is **hidden**.
   - Internal ML risk scores are **never displayed**.
3. In the role dropdown, switch to **`Analyst`**:
   - The **Fraud Alerts** tab appears with risk severity tags (`HIGH`, `MEDIUM`).
4. Switch to **`Admin`**:
   - Full **Audit Log** and **Outbox Dispatch** management tools appear.

### 2. Terminal Proof (API Route Protection)
Show the evaluator that customer tokens get blocked with **403 Forbidden** if they try to access internal APIs:
```powershell
# Customer trying to view fraud alerts -> BLOCKED (403)
curl.exe -i -H "X-User-Role: customer" http://localhost:8000/api/v1/fraud/alerts
```
```powershell
# Analyst accessing fraud alerts -> PERMITTED (200 OK)
curl.exe -i -H "X-User-Role: analyst" http://localhost:8000/api/v1/fraud/alerts
```

---

## 🎭 ACT 2: Real-Time Fraud Triage, Ledger & Account Freeze
*Objective: Prove balanced double-entry accounting, high-risk rollback, and durable account freezing.*

### Scenario A: Normal Approved Transfer
1. On Dashboard, click **New Transfer**.
2. Transfer ₹500 from Account 1 to Account 2.
3. Result: `COMMITTED`, Risk Score $< 35$.
4. **Terminal / DB Proof (Double-Entry Balance):**
   ```powershell
   docker exec -it dbms_postgres psql -U ledger_user -d ledger_db -c "SELECT entry_id, txn_id, account_id, direction, amount FROM LEDGER_ENTRY ORDER BY entry_id DESC LIMIT 2;"
   ```
   *Point out: Exactly one `DEBIT` and one `CREDIT` with equal amounts (Debits = Credits).*

---

### Scenario B: High-Risk Fraud Rollback & Account Freeze
1. On Transfer page, click **Simulate High Risk** (Amount: ₹90,000, Device: 999).
2. Click **Run Fraud Triage & Transfer**.
3. **Point to UI:** It displays `"Transaction Could Not Be Completed. Please contact support."` (Customer is not told about fraud algorithm).
4. **Switch role to Analyst $\rightarrow$ Click Fraud Alerts:**
   - Show the alert: Severity = **`HIGH`**, Decision = **`ROLLBACK`**, Risk Score = **97/100**.
5. **Terminal / DB Proof (Frozen Account & Preserved Balance):**
   ```powershell
   docker exec -it dbms_postgres psql -U ledger_user -d ledger_db -c "SELECT account_id, status, balance FROM ACCOUNT WHERE status = 'FROZEN';"
   ```
   *Point out: The account is `FROZEN`, and the money was NOT deducted!*
6. **Try transferring from that frozen account again in the UI:**
   - It is immediately rejected: `"Source account is currently FROZEN and cannot initiate transfers."`

---

## 🎭 ACT 3: Concurrency & Deadlock Prevention
*Objective: Prove deterministic lock-ordering (`account_id ASC FOR UPDATE`) prevents deadlocks and lost updates.*

### Run Concurrency Benchmark Script
```powershell
docker exec dbms_backend python benchmarking/demo_concurrency.py
```
**What to explain to the evaluator:**
> *"Two simultaneous threads attempt opposing transfers between Account A and Account B ($A \rightarrow B$ and $B \rightarrow A$). Naive databases deadlock here. But our engine enforces ascending lock ordering (`ORDER BY account_id ASC FOR UPDATE`), so both complete in ~100ms with **0 deadlocks** and **total balance strictly conserved**."*

---

## 🎭 ACT 4: Transactional Outbox Pattern & Multi-Database Resiliency
*Objective: Prove PostgreSQL avoids the "Dual-Write Problem" by offloading Redis and MongoDB sync to a background worker.*

### 1. Show Outbox Status in PostgreSQL
```powershell
docker exec -it dbms_postgres psql -U ledger_user -d ledger_db -c "SELECT status, COUNT(*) FROM OUTBOX GROUP BY status;"
```

### 2. Stream Live Outbox Worker Daemon Logs
*(Keep this running in a side terminal while making transfers in the browser)*:
```powershell
docker logs -f --tail 20 dbms_backend
```
*Look for:* `Outbox Worker processed 1 events successfully.`

### 3. Inspect Redis (In-Memory Velocity Cache)
```powershell
# View all keys in Redis (velocity counters and idempotency locks)
docker exec dbms_redis redis-cli KEYS "*"
```
```powershell
# Check velocity count for an active account (e.g. Account 1)
docker exec dbms_redis redis-cli GET "velocity:1"
```

### 4. Inspect MongoDB (Forensic Evidence Document Store)
```powershell
# Show the rich JSON forensic evidence saved for high-risk rollback
docker exec dbms_mongodb mongosh fraud_triage_db --eval "db.fraud_evidence.findOne({decision: 'ROLLBACK'})"
```

---

## 🎭 ACT 5: Tamper-Evident SHA-256 Audit Log
*Objective: Prove that PostgreSQL triggers cryptographically hash-chain audit rows and immediately detect tampering.*

### 1. Verify Intact Hash Chain (Normal State)
- In UI: Switch role to **`Admin`** $\rightarrow$ Click **Audit** $\rightarrow$ Click **Verify Hash Chain**.
- Or via API:
  ```powershell
  curl.exe -s -H "X-User-Role: admin" http://localhost:8000/api/v1/audit/verify/chain
  ```
- Result: `"is_valid": true, "message": "Verified N audit rows. Hash chain is 100% valid and tamper-free."`

### 2. Simulate Attacker Tampering with the Database (The "Wow" Factor)
Run this command to simulate an attacker altering an audit row's stored hash:
```powershell
docker exec dbms_postgres psql -U ledger_user -d ledger_db -c "UPDATE AUDIT_LOG SET row_hash = 'badhash00000000000000000000000000000000000000000000000000000000' WHERE audit_id = (SELECT MAX(audit_id) FROM AUDIT_LOG);"
```

### 3. Re-Verify Hash Chain (Tamper Caught!)
- In UI: Click **Verify Hash Chain** again.
- Or via API:
  ```powershell
  curl.exe -s -H "X-User-Role: admin" http://localhost:8000/api/v1/audit/verify/chain
  ```
- **Result:** Red Alert Box!
  > `"is_valid": false, "tampered_audit_id": <ID>, "message": "Tampering detected: row content does not match stored SHA-256 row_hash."`

### 4. Restore Clean State (Optional / Reset)
```powershell
docker exec dbms_backend python -c "from backend.app.database.seed import seed_database; seed_database()"
```

---

## 🏆 GRAND FINALE: Run the 16-Test Automated Suite
End the demo by running the full automated verification test suite:
```powershell
docker exec dbms_backend pytest -v tests/
```
**Point to the terminal:**
- **16 Passed, 0 Failures**
- Covers: Audit hash-chain validity, tamper detection, concurrency deadlocks, ML model inference & fail-safe fallback, double-entry balance reconciliation, outbox retry resiliency, and security role gating.

---

## 🐳 Docker Desktop GUI Cheat Sheet (Visual Demonstrations)

| What to Show | How to Show in Docker Desktop | What It Proves |
| :--- | :--- | :--- |
| **Containers List** | Click **Containers** $\rightarrow$ Expand `docker` | 4 isolated containers running with healthchecks on Postgres and Redis. |
| **Live Backend Logs** | Click `dbms_backend` $\rightarrow$ **Logs** tab | Live stream of HTTP transfers and Outbox worker processing events. |
| **Resource Usage** | Click `dbms_backend` $\rightarrow$ **Stats** tab | CPU & Memory efficiency (~100 MB RAM) during transfers. |
| **In-Browser Terminal**| Click `dbms_postgres` $\rightarrow$ **Exec** tab | Direct access to run `psql -U ledger_user -d ledger_db`. |
