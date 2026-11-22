import pytest

@pytest.mark.parametrize("path",["/api/v1/fraud/alerts","/api/v1/fraud/analysts","/api/v1/audit/verify/chain",
    "/api/v1/admin/status","/api/v1/admin/benchmarks","/api/v1/accounts/reconcile/all"])
def test_customer_forbidden(client,path):
    assert client.get(path).status_code==403

def test_cookie_and_header_roles(client):
    assert client.post("/api/v1/auth/role",json={"role":"analyst"}).status_code==200
    assert client.get("/ui/alerts").status_code==200
    assert client.get("/api/v1/fraud/alerts").status_code==200
    assert client.get("/api/v1/admin/status").status_code==403
    assert client.get("/api/v1/admin/status",headers={"X-User-Role":"admin"}).status_code==200

def test_invalid_roles_rejected(client):
    assert client.get("/api/v1/accounts",headers={"X-User-Role":"owner"}).status_code==400
    assert client.post("/api/v1/auth/role",json={"role":"owner"}).status_code==422

def test_seed_endpoint_cannot_reset_data(client):
    assert client.post("/api/v1/admin/seed",headers={"X-User-Role":"admin"}).status_code==409

def test_ui_page_permissions(client):
    assert client.get("/ui/alerts").status_code==403
    assert client.get("/ui/audit").status_code==403
    assert client.get("/ui/benchmarks").status_code==403

def test_customer_cannot_create_customers_or_accounts(client):
    assert client.post("/api/v1/customers",json={
        "name":"New Customer","email":"new@example.test","kyc_status":"PENDING"
    }).status_code==403
    assert client.post("/api/v1/accounts",json={
        "customer_id":1,"account_type":"SAVINGS","initial_balance":"100.00"
    }).status_code==403
