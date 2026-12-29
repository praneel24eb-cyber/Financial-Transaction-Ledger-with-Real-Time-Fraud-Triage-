from concurrent.futures import ThreadPoolExecutor
from backend.app.fraud.infer import fraud_engine
from backend.app.services.query_service import select

def test_review_notes_and_transitions(monkeypatch,post_transfer,client):
    monkeypatch.setattr(fraud_engine,"score_transaction",lambda f:(65,"REVIEW","test"))
    post_transfer()
    headers={"X-User-Role":"analyst"}
    alert=client.get("/api/v1/fraud/alerts",headers=headers).json()[0]
    assert alert["amount"]=="500.00"
    path="/api/v1/fraud/alerts/"+str(alert["alert_id"])+"/review"
    payload={"analyst_id":1,"decision":"ESCALATE","notes":"Needs further review <script>text</script>"}
    assert client.post(path,json=payload,headers=headers).status_code==201
    assert select("SELECT status FROM FRAUD_ALERT")[0]["status"]=="OPEN"
    payload.update(decision="FALSE_POSITIVE",notes="Confirmed by customer.")
    assert client.post(path,json=payload,headers=headers).status_code==201
    assert select("SELECT status FROM FRAUD_ALERT")[0]["status"]=="DISMISSED"
    assert select("SELECT notes FROM ANALYST_REVIEW ORDER BY review_id")[-1]["notes"]=="Confirmed by customer."
    assert client.post(path,json=payload,headers=headers).status_code==409

def test_terminal_review_race(monkeypatch,post_transfer,client):
    monkeypatch.setattr(fraud_engine,"score_transaction",lambda f:(65,"REVIEW","test"));post_transfer()
    def review(_):
        return client.post("/api/v1/fraud/alerts/1/review",json={"analyst_id":1,"decision":"CONFIRM_FRAUD"},
            headers={"X-User-Role":"analyst"}).status_code
    with ThreadPoolExecutor(max_workers=2) as executor:results=list(executor.map(review,range(2)))
    assert sorted(results)==[201,409]
