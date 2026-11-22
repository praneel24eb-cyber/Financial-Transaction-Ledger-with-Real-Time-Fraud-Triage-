-- Run as schema owner after creating ledger_app_role using a configured password.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO ledger_app_role;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO ledger_app_role;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ledger_app_role;
GRANT INSERT, UPDATE ON CUSTOMER,ACCOUNT,DEVICE,MERCHANT,TRANSACTION,FRAUD_RESULT,FRAUD_ALERT,ANALYST,ANALYST_REVIEW,OUTBOX,TRANSFER_REQUEST TO ledger_app_role;
GRANT INSERT ON LEDGER_ENTRY TO ledger_app_role;
REVOKE UPDATE,DELETE,TRUNCATE ON LEDGER_ENTRY,AUDIT_LOG FROM ledger_app_role;
REVOKE INSERT ON AUDIT_LOG FROM ledger_app_role;
REVOKE ALL ON AUDIT_CHAIN_HEAD FROM ledger_app_role;
-- Audit inserts and head updates run only through the fixed-search-path trigger.
