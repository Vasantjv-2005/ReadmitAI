from pathlib import Path

import joblib
import pandas as pd
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_PATH = ROOT_DIR / "app" / "data" / "readmission_records.csv"
MODEL_PATH = ROOT_DIR / "models" / "readmission_model_calibrated.joblib"
OUTPUT_PATH = ROOT_DIR / "app" / "reports" / "model_evaluation.csv"

TARGET = "readmitted_30d"
FEATURES = [
    "age",
    "sex",
    "payer",
    "prior_admissions_12m",
    "ed_visits_12m",
    "chronic_condition_count",
    "length_of_stay_days",
    "medication_count",
    "discharge_disposition",
    "follow_up_scheduled",
]


def main() -> None:
    data = pd.read_csv(DATA_PATH)
    X = data[FEATURES]
    y = data[TARGET]

    _, X_test, _, y_test = train_test_split(
        X,
        y,
        test_size=0.2,
        random_state=42,
        stratify=y,
    )

    model = joblib.load(MODEL_PATH)
    probabilities = model.predict_proba(X_test)[:, 1]
    predictions = (probabilities >= 0.5).astype(int)

    metrics = {
        "test_records": len(y_test),
        "synthetic_positive_rate": float(y_test.mean()),
        "average_precision": float(average_precision_score(y_test, probabilities)),
        "roc_auc": float(roc_auc_score(y_test, probabilities)),
        "brier_score": float(brier_score_loss(y_test, probabilities)),
        "recall_at_0_5_threshold": float(recall_score(y_test, predictions)),
        "threshold": 0.5,
        "data_type": "synthetic",
        "notice": (
            "Synthetic-data demonstration metrics only. "
            "Not clinical validation or real-world performance."
        ),
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([metrics]).to_csv(OUTPUT_PATH, index=False)

    print(pd.DataFrame([metrics]).to_string(index=False))
    print(f"\nReport saved to: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()