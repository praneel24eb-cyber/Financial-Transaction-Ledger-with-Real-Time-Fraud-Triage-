"""Safe, explicit synthetic fixtures. Never resets existing data or trains a model."""
from decimal import Decimal
from backend.app.repositories.db import db_manager
from backend.app.services.ledger_service import ledger_service, utcnow

def seed_database(num_customers=10,num_accounts=15):
    if num_customers < 2 or num_accounts < 2:
        raise ValueError("At least two customers and accounts are required")
    now=utcnow()
    with db_manager.get_connection() as conn:
        with conn.cursor() as cur:
            db_manager.begin_write(cur)
            cur.execute("SELECT COUNT(*) AS count FROM CUSTOMER")
            if cur.fetchone()["count"]:
                raise ValueError("Seeding requires an empty database. Existing data was not changed.")
            indian_names=["Aarav Sharma","Priya Patel","Rohan Mehta","Ananya Iyer",
                "Vikram Singh","Diya Reddy","Arjun Nair","Sneha Gupta",
                "Karthik Rao","Meera Joshi","Aditya Verma","Ishaan Kumar",
                "Kavya Desai","Nikhil Bhat","Riya Malhotra"]
            customers=[]
            for i in range(num_customers):
                name=indian_names[i] if i<len(indian_names) else f"Customer {i+1}"
                cur.execute("""INSERT INTO CUSTOMER(name,email,kyc_status,created_at)
                    VALUES (%s,%s,'VERIFIED',%s) RETURNING customer_id""",
                    (name,f"customer{i+1}@example.test",now))
                cid=cur.fetchone()["customer_id"]
                customers.append(cid)
                cur.execute("INSERT INTO DEVICE(customer_id,fingerprint,first_seen) VALUES (%s,%s,%s)",
                            (cid,f"demo-device-{cid}",now))
            accounts=[]
            for i in range(num_accounts):
                cur.execute("""INSERT INTO ACCOUNT(customer_id,account_type,balance,opening_balance,status,created_at)
                    VALUES (%s,'SAVINGS',%s,%s,'ACTIVE',%s) RETURNING account_id""",
                    (customers[i%len(customers)],Decimal("100000.00"),Decimal("100000.00"),now))
                accounts.append(cur.fetchone()["account_id"])
            for name in ["Rhea Sharma","Amit Patel","David Miller"]:
                cur.execute("INSERT INTO ANALYST(name,role) VALUES (%s,'Fraud analyst')",(name,))
            for name,country in [("Local Store","IN"),("Global Store","US")]:
                cur.execute("INSERT INTO MERCHANT(name,category,country,created_at) VALUES (%s,'Retail',%s,%s)",(name,country,now))
            conn.commit()
    # Use the real engine so balances, alerts, and outbox records agree.
    ledger_service.execute_transfer(accounts[0],accounts[1],"250.00",request_key="seed-transfer-001",actor="seed")

if __name__ == "__main__":
    seed_database()