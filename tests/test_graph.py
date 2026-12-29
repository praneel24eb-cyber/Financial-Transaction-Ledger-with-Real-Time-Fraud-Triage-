from decimal import Decimal

import pytest
from backend.app.fraud.infer import fraud_engine
from backend.app.repositories.db import db_manager

ROOT = "/api/v1/graph"
AUTH = {"X-User-Role": "analyst"}


@pytest.mark.parametrize("path", ["/ui/network", ROOT+"/network", ROOT+"/account/1",
                                 ROOT+"/trace/1", ROOT+"/patterns"])
def test_network_demo_roles(client, path):
    assert client.get(path).status_code == 403
    assert "Transaction network" not in client.get("/").text
    for role in ("analyst", "admin"):
        response = client.get(path.replace("/1", "/101")+"?example=true",
                              headers={"X-User-Role": role})
        assert response.status_code == 200, response.text


def test_grouping_filters_and_legacy(client, post_transfer):
    assert client.get(ROOT+"/network", headers=AUTH).json()["nodes"] == []
    assert client.get(ROOT+"/account/1", headers=AUTH).status_code == 404
    for amount in ["30.10", "40.20"]:
        assert post_transfer(amount).status_code == 201
    with db_manager.get_connection() as conn, conn.cursor() as cur:
        cur.execute("""UPDATE "transaction" SET source_account_id=NULL,
                    destination_account_id=NULL,requested_amount=NULL WHERE txn_id=1""")
        conn.commit()
    data = client.get(ROOT+"/network", headers=AUTH).json()
    edge, = data["edges"]
    assert (edge["source"], edge["target"], edge["count"], edge["total"]) == ("1","2",2,"70.30")
    assert data["skipped"] == 0
    assert client.get(ROOT+"/account/1", headers=AUTH).json()["account"]["outgoing"] == "70.30"
    assert client.get(ROOT+"/trace/1", headers=AUTH).json()["paths"] == {"2":["1"]}
    for query in ("minimum=31", "maximum=32", "through=1"):
        data = client.get(ROOT+"/network?"+query, headers=AUTH).json()
        assert data["edges"][0]["count"] == 1
    with db_manager.get_connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE ledger_entry SET amount='1.00' WHERE direction='DEBIT' AND txn_id=1")
        conn.commit()
    assert client.get(ROOT+"/network", headers=AUTH).json()["skipped"] == 1


def test_attempts_do_not_move_money(client, post_transfer, monkeypatch):
    assert post_transfer().status_code == 201
    monkeypatch.setattr(fraud_engine, "score_transaction", lambda _: (91, "ROLLBACK", "test"))
    assert post_transfer("400.00").status_code == 201
    data = client.get(ROOT+"/network", headers=AUTH).json()
    assert len(data["edges"]) == 1 and data["nodes"][0]["risk"] == 10
    data = client.get(ROOT+"/network?declined=true", headers=AUTH).json()
    assert len(data["edges"]) == 2
    assert data["nodes"][0]["status"] == "FROZEN" and data["nodes"][0]["risk"] == 91
    assert sum(Decimal(e["total"]) for e in data["edges"]) == Decimal("500")
    assert client.get(ROOT+"/trace/1?decision=ROLLBACK", headers=AUTH).json()["paths"] == {}


@pytest.mark.parametrize("query", ["minimum=-1", "minimum=50&maximum=10", "minimum=1.111",
                                   "date_to=9999-12-31", "date_from=2026-06-12&date_to=2026-06-01"])
def test_graph_filter_validation(client, query):
    assert client.get(ROOT+"/network?"+query, headers=AUTH).status_code == 422


def test_example_isolated_and_chronological(client):
    data = client.get(ROOT+"/patterns?example=true", headers=AUTH).json()
    assert {p["kind"] for p in data} == {"Circular transfer", "Rapid onward transfer", "Fan-in", "Fan-out"}
    assert any(p["ids"] == ["1","2","3"] for p in data)
    paths = client.get(ROOT+"/trace/101?example=true", headers=AUTH).json()["paths"]
    assert paths["103"] == ["1","2"] and "101" not in paths
    # 102 sent to 103 before receiving from 104.
    assert "103" not in client.get(ROOT+"/trace/104?example=true", headers=AUTH).json()["paths"]
    assert not client.get(ROOT+"/network?example=true&date_to=2026-01-14", headers=AUTH).json()["edges"]
    assert not client.get(ROOT+"/network", headers=AUTH).json()["edges"]
