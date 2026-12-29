# 🐳 Complete Docker Command Reference & Demo Guide
**Project:** Financial Transaction Ledger with Real-Time Fraud Triage
**Architecture:** 4-Tier Polyglot Microservices (PostgreSQL 15+, Redis 7, MongoDB 6, FastAPI Backend)

---

## 1. Stack Lifecycle & Container Management

### Start All Containers (Detached Mode)
```powershell
docker compose -f docker/docker-compose.yml up -d
```
*Spins up all 4 services in the background.*

### Rebuild and Start (Clean Build)
```powershell
docker compose -f docker/docker-compose.yml up -d --build
```
*Recompiles the Python backend container with any newly updated code or dependencies.*

### Stop All Containers
```powershell
docker compose -f docker/docker-compose.yml down
```
*Stops and cleanly removes all containers, networks, and internal allocations.*

### Stop and Wipe All Data Volumes (Total Reset)
```powershell
docker compose -f docker/docker-compose.yml down -v
```
*(Use only if you want to completely erase the database volumes and start from ground zero).*

### Restart Only the Backend Container
```powershell
docker restart dbms_backend
```

---

## 2. Cluster Health & Status Inspection

### Check Running Containers and Port Mappings
```powershell
docker compose -f docker/docker-compose.yml ps
```
Or standard Docker:
```powershell
docker ps
```
*Look for: `dbms_postgres` (healthy on 5432), `dbms_redis` (healthy on 6379), `dbms_mongodb` (on 27017), `dbms_backend` (on 8000).*

### Live Real-Time Resource Usage (CPU, Memory, Network I/O)
```powershell
docker stats dbms_backend dbms_postgres dbms_redis dbms_mongodb
```
*Shows a live updating terminal dashboard of CPU %, Memory usage (MB), and Network traffic for all 4 containers.*

---

## 3. Streaming Live Logs During Demo

### Stream Live Backend Server & Outbox Worker Logs
```powershell
docker logs -f --tail 30 dbms_backend
```
*Run this in a dedicated terminal during the demo to show real-time HTTP requests and the background Outbox Worker processing events.*

### View Database Logs (PostgreSQL Engine)
```powershell
docker logs --tail 30 dbms_postgres
```

### View Redis Cache Logs
```powershell
docker logs --tail 30 dbms_redis
```

---

## 4. Live Service Inspection Commands (Show Inside Each Container)

### 🐘 PostgreSQL Container (`dbms_postgres`)

#### Open Interactive SQL Prompt (`psql`)
```powershell
docker exec -it dbms_postgres psql -U ledger_user -d ledger_db
```
Inside the `psql` prompt:
- `\dt` $\rightarrow$ List all relational tables
- `\d+ mv_daily_transaction_summary` $\rightarrow$ Inspect Materialized View definition and indexes
- `\q` $\rightarrow$ Exit

#### One-Liner: Check Double-Entry Ledger Entries (Debits = Credits)
```powershell
docker exec -it dbms_postgres psql -U ledger_user -d ledger_db -c "SELECT entry_id, txn_id, account_id, direction, amount FROM LEDGER_ENTRY ORDER BY entry_id DESC LIMIT 4;"
```

#### One-Liner: Check Frozen Accounts (Fraud Triage Proof)
```powershell
docker exec -it dbms_postgres psql -U ledger_user -d ledger_db -c "SELECT account_id, status, balance FROM ACCOUNT WHERE status = 'FROZEN';"
```

#### One-Liner: Check Outbox Queue Status
```powershell
docker exec -it dbms_postgres psql -U ledger_user -d ledger_db -c "SELECT status, COUNT(*) FROM OUTBOX GROUP BY status;"
```

#### One-Liner: Inject Tampered Hash to Prove Cryptographic Chain Audit
```powershell
docker exec dbms_postgres psql -U ledger_user -d ledger_db -c "UPDATE AUDIT_LOG SET row_hash = 'badhash00000000000000000000000000000000000000000000000000000000' WHERE audit_id = (SELECT MAX(audit_id) FROM AUDIT_LOG);"
```

---

### 🔴 Redis Container (`dbms_redis`)

#### View All Cached Keys
```powershell
docker exec dbms_redis redis-cli KEYS "*"
```

#### Check Velocity Counter for an Account
```powershell
docker exec dbms_redis redis-cli GET "velocity:1"
```

#### Check Idempotency Guard Keys
```powershell
docker exec dbms_redis redis-cli KEYS "idemp:*"
```

#### Open Interactive Redis Shell
```powershell
docker exec -it dbms_redis redis-cli
```
*(Type `exit` to leave).*

---

### 🍃 MongoDB Container (`dbms_mongodb`)

#### Query Forensic Fraud Evidence Document
```powershell
docker exec dbms_mongodb mongosh fraud_triage_db --eval "db.fraud_evidence.findOne({decision: 'ROLLBACK'})"
```
*Prints the full nested JSON evidence document including Isolation Forest ML features, risk score, and rule hits.*

#### Count Total Processed Evidence Documents
```powershell
docker exec dbms_mongodb mongosh fraud_triage_db --eval "db.fraud_evidence.countDocuments()"
```

#### View Raw Outbox Event Archive
```powershell
docker exec dbms_mongodb mongosh fraud_triage_db --eval "db.raw_events.findOne()"
```

---

### ⚡ Backend Container (`dbms_backend`)

#### Run the Concurrency & Deadlock Benchmark
```powershell
docker exec dbms_backend python benchmarking/demo_concurrency.py
```
*Spawns 2 simultaneous threads transferring in opposite directions; proves 0 deadlocks and 100% balance conservation.*

#### Run the Full Automated Test Suite (16 Tests)
```powershell
docker exec dbms_backend pytest -v tests/
```
*Runs all 16 unit and integration test cases in green.*

#### Re-Seed Database with Clean Synthetic Data (Reset State)
```powershell
docker exec dbms_backend python -c "from backend.app.database.seed import seed_database; seed_database()"
```

#### Open Interactive Bash Shell Inside Container
```powershell
docker exec -it dbms_backend bash
```
*(Type `exit` to return to Windows).*
