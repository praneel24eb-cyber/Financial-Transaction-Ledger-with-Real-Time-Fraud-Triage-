-- Run only in a disposable seeded database. This measures SQL accounting, not ML.
\set src random(1, 10)
\set offset random(1, 9)
\set dst ((:src + :offset - 1) % 10) + 1
\set amount random(10, 500)
BEGIN;
SELECT pg_advisory_xact_lock(99999);
SELECT account_id FROM ACCOUNT WHERE account_id IN (:src,:dst) ORDER BY account_id FOR UPDATE;
INSERT INTO TRANSACTION(txn_type,status,source_account_id,destination_account_id,requested_amount)
VALUES ('TRANSFER','COMMITTED',:src,:dst,:amount) RETURNING txn_id
\gset
INSERT INTO LEDGER_ENTRY(txn_id,account_id,direction,amount) VALUES (:txn_id,:src,'DEBIT',:amount),(:txn_id,:dst,'CREDIT',:amount);
UPDATE ACCOUNT SET balance=balance-:amount WHERE account_id=:src;
UPDATE ACCOUNT SET balance=balance+:amount WHERE account_id=:dst;
COMMIT;
