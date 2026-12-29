from datetime import datetime, timedelta, timezone
from backend.app.fraud.infer import FraudInferenceEngine
from backend.app.fraud.features import extract_fraud_features
from backend.app.services.ledger_service import ledger_service
from backend.app.repositories.db import db_manager

class FixedModel:
    def __init__(self,value=0.9):self.value=value
    def decision_function(self,x):return [self.value]

def engine(value=0.9):
    model=FraudInferenceEngine()
    model.model_meta={"model":FixedModel(value),"min_score":0,"max_score":1,"version":"test"}
    return model

def features(amount=250):
    return dict(amount=amount,velocity_1h=1,deviation_30d_pct=10,hour_of_day=14,location_change=0)

def test_fraud_scoring_normal_transaction():
    assert engine().score_transaction(features())[:2]==(10,"APPROVE")

def test_fraud_model_failure_failsafe_fallback():
    model=FraudInferenceEngine()
    assert model.score_transaction(features())==(65,"REVIEW","FAILSAFE_FALLBACK")
    model.model_meta={"model":object()}
    assert model.score_transaction(features())==(65,"REVIEW","FAILSAFE_FALLBACK")

def test_malformed_model_artifact_activates_fallback(tmp_path,monkeypatch):
    import joblib
    from backend.app.config import settings
    artifact=tmp_path/"malformed.joblib"
    joblib.dump({"model":object()},artifact)
    monkeypatch.setattr(settings,"MODEL_PATH",str(artifact))
    model=FraudInferenceEngine()
    assert model.model_meta is None
    assert model.score_transaction(features())==(65,"REVIEW","FAILSAFE_FALLBACK")

def test_admin_status_handles_invalid_loaded_model(client,monkeypatch):
    from backend.app.fraud.infer import fraud_engine
    monkeypatch.setattr(fraud_engine,"model_meta",{"model":object()})
    response=client.get("/api/v1/admin/status",headers={"X-User-Role":"admin"})
    assert response.status_code==200
    assert response.json()["model_status"]=="FAILSAFE_FALLBACK"
    assert response.json()["model_version"]=="FAILSAFE_FALLBACK"

def test_thresholds_and_overrides():
    assert engine(0.5).score_transaction(features())[:2]==(50,"REVIEW")
    assert engine(0.2).score_transaction(features())[:2]==(80,"REVIEW")
    assert engine(0.19).score_transaction(features())[:2]==(81,"ROLLBACK")
    assert engine().score_transaction(features(50000))[:2]==(85,"ROLLBACK")

def test_velocity_includes_pending_outbox():
    ledger_service.execute_transfer(1,2,"10.00")
    result=extract_fraud_features(1,20,1)
    assert result["velocity_1h"]==2
    assert result["avg_amount_30d"]==10
    assert result["deviation_30d_pct"]==100

def test_velocity_ignores_future_dated_transactions():
    future=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat()
    with db_manager.get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO "transaction"
                (txn_type,status,initiated_at,source_account_id,destination_account_id,requested_amount)
                VALUES ('TRANSFER','ROLLED_BACK',%s,1,2,'10.00')""",(future,))
        conn.commit()
    assert extract_fraud_features(1,20)["velocity_1h"]==1


def test_training_saves_configured_artifact_and_reloads_active_model(tmp_path, monkeypatch):
    import hashlib
    from pathlib import Path
    from backend.app.config import settings
    from backend.app.fraud.infer import fraud_engine
    from backend.app.fraud.train import train_isolation_forest_model

    bundled = Path(__file__).resolve().parents[1] / "backend/app/fraud/isolation_forest.joblib"
    original_digest = hashlib.sha256(bundled.read_bytes()).hexdigest()
    target = tmp_path / "nested" / "trained.joblib"
    monkeypatch.setattr(settings, "MODEL_PATH", str(target))
    monkeypatch.setattr(settings, "MODEL_VERSION", "test-training")
    monkeypatch.setattr(fraud_engine, "model_meta", {"version": "stale"})
    ledger_service.execute_transfer(1, 2, "10.00")

    metadata = train_isolation_forest_model()

    assert target.is_file()
    assert metadata["historical_samples"] == 1
    assert metadata["synthetic_samples"] == 1050
    assert metadata["model"].n_features_in_ == 5
    assert fraud_engine.model_meta["version"] == "test-training"
    loaded = FraudInferenceEngine()
    risk, decision, version = loaded.score_transaction(features())
    assert 0 <= risk <= 100 and decision in {"APPROVE", "REVIEW", "ROLLBACK"}
    assert version == "test-training"
    assert not list(target.parent.glob(".model-*.joblib"))
    assert hashlib.sha256(bundled.read_bytes()).hexdigest() == original_digest


def test_failed_model_save_preserves_previous_artifact(tmp_path, monkeypatch):
    import pytest
    import backend.app.fraud.train as training
    from backend.app.config import settings
    target = tmp_path / "previous.joblib"
    target.write_bytes(b"previous artifact")
    monkeypatch.setattr(settings, "MODEL_PATH", str(target))

    def failing_save(*args, **kwargs):
        raise OSError("injected write failure")

    monkeypatch.setattr(training.joblib, "dump", failing_save)
    with pytest.raises(OSError, match="injected"):
        training.train_isolation_forest_model()
    assert target.read_bytes() == b"previous artifact"
    assert not list(tmp_path.glob(".model-*.joblib"))
