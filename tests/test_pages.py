import pytest
from backend.app.config import settings

@pytest.mark.parametrize("path",["/","/ui/transfer","/ui/history","/ui/alerts","/ui/audit","/ui/benchmarks"])
def test_pages_render(client,path):
    response=client.get(path,headers={"X-User-Role":"admin"})
    assert response.status_code==200
    assert 'js/app.js' in response.text
    assert 'Demo role' in response.text

def test_readiness_does_not_create_missing_database(client,tmp_path,monkeypatch):
    missing=tmp_path/"nonexistent.db"
    monkeypatch.setattr(settings,"SQLITE_PATH",str(missing))
    assert client.get("/health/live").status_code==200
    assert client.get("/health/ready").status_code==503
    assert client.get("/api/v1/accounts").status_code==503
    assert not missing.exists()

def test_schema_init_preserves_data(client):
    from backend.app.repositories.db import db_manager
    before=client.get("/api/v1/accounts").json()
    db_manager.init_db()
    assert client.get("/api/v1/accounts").json()==before
