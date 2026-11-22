from datetime import datetime, timedelta, timezone
from backend.app.repositories.db import db_manager

def extract_fraud_features(source_account_id, amount, device_id=None, merchant_id=None, cursor=None):
    # SQL is authoritative: cache delivery lag must never suppress recent attempts.
    if cursor is None:
        with db_manager.get_connection() as conn:
            with conn.cursor() as cur:
                return extract_fraud_features(source_account_id,amount,device_id,merchant_id,cur)
    now = datetime.now(timezone.utc)
    cursor.execute("""SELECT amount FROM LEDGER_ENTRY
        WHERE account_id=%s AND direction='DEBIT' AND created_at >= %s AND created_at <= %s""",
        (source_account_id,(now-timedelta(days=30)).isoformat(),now.isoformat()))
    amounts = [float(row["amount"]) for row in cursor.fetchall()]
    average = sum(amounts)/len(amounts) if amounts else 0
    cursor.execute("""SELECT COUNT(*) AS count FROM "transaction"
        WHERE source_account_id=%s AND initiated_at >= %s AND initiated_at <= %s""",
        (source_account_id,(now-timedelta(hours=1)).isoformat(),now.isoformat()))
    velocity = cursor.fetchone()["count"] + 1
    known = False
    if device_id:
        cursor.execute("""SELECT txn_id FROM "transaction" WHERE source_account_id=%s
            AND device_id=%s AND status='COMMITTED' LIMIT 1""", (source_account_id,device_id))
        known = cursor.fetchone() is not None
    location = 0.0
    if merchant_id:
        cursor.execute("SELECT country FROM MERCHANT WHERE merchant_id=%s", (merchant_id,))
        row = cursor.fetchone()
        location = float(bool(row and row["country"] != "IN"))
    if not known and amount >= 25000:
        location = 1.0
    return dict(amount=float(amount), velocity_1h=float(velocity),
        deviation_30d_pct=max(0.0,(amount-average)/average*100) if average else 0.0,
        hour_of_day=float(now.hour),location_change=location,device_changed=float(not known),
        avg_amount_30d=average)