from pathlib import Path

import joblib
import pandas as pd
from sklearn.model_selection import train_test_split

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_PATH = ROOT_DIR / "app" / "data" / "readmission_records.csv"
MODEL_PATH = ROOT_DIR / "models" / "readmission_model_calibrated.joblib"
OUTPUT_PATH = ROOT_DIR / "app" / "reports" / "fairness_audit.csv"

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


def group_audit(
    test_data: pd.DataFrame,
    probabilities,
    group_column: str,
) -> pd.DataFrame:
    audit_data = test_data[[group_column, TARGET]].copy()
    audit_data["predicted_probability"] = probabilities

    results = (
        audit_data.groupby(group_column, dropna=False)
        .agg(
            records=(TARGET, "size"),
            observed_readmission_rate=(TARGET, "mean"),
            average_predicted_risk=("predicted_probability", "mean"),
        )
        .reset_index()
        .rename(columns={group_column: "group"})
    )

    results.insert(0, "audited_attribute", group_column)
    return results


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

    test_data = X_test.copy()
    test_data[TARGET] = y_test.to_numpy()

    model = joblib.load(MODEL_PATH)
    probabilities = model.predict_proba(X_test)[:, 1]

    audit_results = pd.concat(
        [
            group_audit(test_data, probabilities, "sex"),
            group_audit(test_data, probabilities, "payer"),
        ],
        ignore_index=True,
    )

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    audit_results.to_csv(OUTPUT_PATH, index=False)

    print(audit_results.to_string(index=False))
    print(f"\nAudit saved to: {OUTPUT_PATH}")
    print(
        "\nNote: Results use synthetic data and are descriptive only; "
        "they do not establish clinical or real-world fairness."
    )


if __name__ == "__main__":
    main()