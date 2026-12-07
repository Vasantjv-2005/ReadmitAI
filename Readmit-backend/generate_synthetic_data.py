from pathlib import Path

import numpy as np
import pandas as pd


SEED = 42
N_RECORDS = 25_000
OUTPUT_PATH = Path(__file__).resolve().parent / "app" / "data" / "readmission_records.csv"


def generate_dataset(n_records: int = N_RECORDS) -> pd.DataFrame:
    rng = np.random.default_rng(SEED)

    age = rng.integers(18, 91, size=n_records)
    sex = rng.choice(["female", "male"], size=n_records, p=[0.52, 0.48])
    payer = rng.choice(
        ["Medicare", "Medicaid", "Private", "Self-pay", "Other"],
        size=n_records,
        p=[0.34, 0.22, 0.30, 0.08, 0.06],
    )

    prior_admissions_12m = np.clip(
        rng.poisson(lam=0.55 + (age >= 65) * 0.35, size=n_records), 0, 8
    )
    ed_visits_12m = np.clip(
        rng.poisson(lam=0.8 + prior_admissions_12m * 0.35, size=n_records), 0, 10
    )
    chronic_condition_count = np.clip(
        rng.poisson(lam=1.1 + (age >= 65) * 0.8, size=n_records), 0, 8
    )
    length_of_stay_days = np.clip(
        rng.gamma(shape=2.0, scale=2.0, size=n_records).round().astype(int), 1, 30
    )
    medication_count = np.clip(
        rng.poisson(lam=5.0 + chronic_condition_count * 1.2, size=n_records), 0, 30
    )

    discharge_disposition = rng.choice(
        ["home", "home_health", "skilled_nursing", "rehab", "other"],
        size=n_records,
        p=[0.66, 0.12, 0.12, 0.07, 0.03],
    )
    follow_up_scheduled = rng.choice([0, 1], size=n_records, p=[0.38, 0.62])
    discharge_to_home = (discharge_disposition == "home").astype(int)

    # Synthetic label mechanism for a demonstrable pipeline only.
    # It is not a clinical risk model and does not represent real-world rates.
    log_odds = (
        -2.35
        + 0.025 * (age - 50)
        + 0.42 * prior_admissions_12m
        + 0.16 * ed_visits_12m
        + 0.22 * chronic_condition_count
        + 0.035 * length_of_stay_days
        + 0.025 * medication_count
        + 0.35 * (discharge_disposition == "skilled_nursing")
        + 0.20 * (discharge_disposition == "rehab")
        - 0.35 * follow_up_scheduled
    )
    probability = 1 / (1 + np.exp(-log_odds))
    readmitted_30d = rng.binomial(1, probability)

    discharge_date = pd.Timestamp("2024-01-01") + pd.to_timedelta(
        rng.integers(0, 730, size=n_records), unit="D"
    )

    return pd.DataFrame(
        {
            "patient_id": [f"SYN-{i:06d}" for i in range(1, n_records + 1)],
            "discharge_date": discharge_date.date,
            "age": age,
            "sex": sex,
            "payer": payer,
            "prior_admissions_12m": prior_admissions_12m,
            "ed_visits_12m": ed_visits_12m,
            "chronic_condition_count": chronic_condition_count,
            "length_of_stay_days": length_of_stay_days,
            "medication_count": medication_count,
            "discharge_disposition": discharge_disposition,
            "follow_up_scheduled": follow_up_scheduled,
            "readmitted_30d": readmitted_30d,
            "synthetic_record": True,
        }
    )


def main() -> None:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    dataset = generate_dataset()
    dataset.to_csv(OUTPUT_PATH, index=False)

    print(f"Created: {OUTPUT_PATH}")
    print(f"Rows: {len(dataset):,}")
    print(f"Columns: {len(dataset.columns)}")
    print(f"Synthetic positive-label rate: {dataset['readmitted_30d'].mean():.1%}")
    print("Label source: simulated; not real clinical outcomes.")


if __name__ == "__main__":
    main()