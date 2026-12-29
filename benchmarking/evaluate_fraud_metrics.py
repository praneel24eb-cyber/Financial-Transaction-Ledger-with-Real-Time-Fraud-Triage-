"""Evaluate the active model and complete triage pipeline on labeled synthetic data."""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import sklearn
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score
from backend.app.config import settings
from backend.app.fraud.infer import fraud_engine


def generate_evaluation_dataset(n_normal=5000, n_fraud=250, seed=123):
    if n_normal < 1 or n_fraud < 1:
        raise ValueError("Both normal and fraud sample counts must be positive.")
    rng = np.random.default_rng(seed)
    normal = np.column_stack([
        rng.exponential(1200, n_normal) + 50,
        rng.poisson(1.5, n_normal) + 1,
        rng.exponential(15, n_normal),
        rng.integers(7, 22, n_normal),
        np.zeros(n_normal),
    ])
    fraud = np.column_stack([
        rng.uniform(25000, 150000, n_fraud),
        rng.integers(6, 25, n_fraud),
        rng.uniform(180, 900, n_fraud),
        rng.choice([1, 2, 3, 4, 23], n_fraud),
        np.ones(n_fraud),
    ])
    features = np.vstack([normal, fraud])
    labels = np.concatenate([np.zeros(n_normal, dtype=int), np.ones(n_fraud, dtype=int)])
    order = rng.permutation(len(labels))
    return features[order], labels[order]


def metrics(labels, predictions, scores):
    tn, fp, fn, tp = confusion_matrix(labels, predictions, labels=[0, 1]).ravel()
    return {
        "accuracy": float(accuracy_score(labels, predictions)),
        "precision": float(precision_score(labels, predictions, zero_division=0)),
        "recall": float(recall_score(labels, predictions, zero_division=0)),
        "f1": float(f1_score(labels, predictions, zero_division=0)),
        "roc_auc": float(roc_auc_score(labels, scores)),
        "false_positive_rate": float(fp / (fp + tn)),
        "confusion_matrix": {"true_negative": int(tn), "false_positive": int(fp),
                             "false_negative": int(fn), "true_positive": int(tp)},
    }


def evaluate_model(n_normal=5000, n_fraud=250, seed=123, output=None):
    fraud_engine._load_model()
    metadata = fraud_engine.model_meta
    if not metadata or "model" not in metadata:
        raise RuntimeError("A loadable trained model is required; fallback decisions are not model evaluation.")
    features, labels = generate_evaluation_dataset(n_normal, n_fraud, seed)
    predictions, scores = [], []
    for row in features:
        score, decision, version = fraud_engine.score_transaction(dict(
            amount=float(row[0]), velocity_1h=float(row[1]), deviation_30d_pct=float(row[2]),
            hour_of_day=float(row[3]), location_change=float(row[4])))
        if version == "FAILSAFE_FALLBACK":
            raise RuntimeError("Inference fell back during evaluation; no metrics report was saved.")
        scores.append(score)
        predictions.append(int(decision in {"REVIEW", "ROLLBACK"}))
    model = metadata["model"]
    raw_decision = model.decision_function(features)
    artifact = Path(settings.MODEL_PATH).resolve()
    report = {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "model_version": metadata.get("version"),
        "model_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
        "scikit_learn_version": sklearn.__version__,
        "dataset": {"kind": "synthetic", "seed": seed, "normal_samples": n_normal, "fraud_samples": n_fraud,
                    "features": ["amount", "velocity_1h", "deviation_30d_pct", "hour_of_day", "location_change"]},
        "model_only": metrics(labels, (raw_decision < 0).astype(int), -raw_decision),
        "model_plus_rules_and_triage": metrics(labels, np.asarray(predictions), np.asarray(scores)),
        "limitations": [
            "Synthetic fraud is deliberately high-value, rapid, foreign, and outside normal hours.",
            "Rule overrides can make this synthetic task easy; pipeline metrics are not model-only metrics.",
            "This is not a real-world fraud dataset, independent external validation, or an industry benchmark.",
            "Results do not establish production fraud detection accuracy or customer impact.",
        ],
    }
    text = json.dumps(report, indent=2)
    print(text)
    if output is not None:
        destination = Path(output)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--normal", type=int, default=5000)
    parser.add_argument("--fraud", type=int, default=250)
    parser.add_argument("--seed", type=int, default=123)
    parser.add_argument("--output", type=Path, help="Optional new JSON report path; no historical report is overwritten by default.")
    args = parser.parse_args()
    evaluate_model(args.normal, args.fraud, args.seed, args.output)
