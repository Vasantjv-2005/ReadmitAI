import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from app.core.config import settings
from app.services.data_service import load_discharge_records


TARGET = "readmitted_30d"

NUMERIC_FEATURES = [
    "age",
    "prior_admissions_12m",
    "ed_visits_12m",
    "chronic_condition_count",
    "length_of_stay_days",
    "medication_count",
    "follow_up_scheduled",
]

CATEGORICAL_FEATURES = [
    "sex",
    "payer",
    "discharge_disposition",
]


def main() -> None:
    records = load_discharge_records()
    X = records[NUMERIC_FEATURES + CATEGORICAL_FEATURES]
    y = records[TARGET].astype(int)

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=0.20,
        random_state=42,
        stratify=y,
    )

    numeric_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )

    categorical_pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("encoder", OneHotEncoder(handle_unknown="ignore")),
        ]
    )

    preprocessing = ColumnTransformer(
        transformers=[
            ("numeric", numeric_pipeline, NUMERIC_FEATURES),
            ("categorical", categorical_pipeline, CATEGORICAL_FEATURES),
        ]
    )

    base_model = Pipeline(
        steps=[
            ("preprocessing", preprocessing),
            ("classifier", LogisticRegression(max_iter=1000, random_state=42)),
        ]
    )

    calibrated_model = CalibratedClassifierCV(
        estimator=base_model,
        method="sigmoid",
        cv=5,
    )
    calibrated_model.fit(X_train, y_train)

    probabilities = calibrated_model.predict_proba(X_test)[:, 1]

    average_precision = average_precision_score(y_test, probabilities)
    brier_score = brier_score_loss(y_test, probabilities)

    top_count = min(50, len(y_test))
    top_indices = np.argsort(probabilities)[-top_count:]
    recall_at_50 = (
        int(y_test.iloc[top_indices].sum()) / max(int(y_test.sum()), 1)
    )

    settings.model_dir.mkdir(parents=True, exist_ok=True)
    model_path = settings.model_dir / "readmission_model_calibrated.joblib"
    joblib.dump(calibrated_model, model_path)

    print(f"Test rows: {len(X_test):,}")
    print(f"Test positive labels: {int(y_test.sum()):,}")
    print(f"Calibrated AUC-PR (Average Precision): {average_precision:.4f}")
    print(f"Calibrated Recall@50: {recall_at_50:.4f}")
    print(f"Calibrated Brier score: {brier_score:.4f}")
    print(f"Saved calibrated model: {model_path}")
    print("Metrics are on simulated labels, not clinical validation.")


if __name__ == "__main__":
    main()