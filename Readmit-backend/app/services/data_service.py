from pathlib import Path

import pandas as pd

from app.core.config import settings
from app.repositories.audit_repository import log_audit_event
from app.repositories.patient_repository import (
    bulk_upsert_patient_records,
    count_patient_records,
    list_patient_records,
)

REQUIRED_COLUMNS = {
    "patient_id",
    "discharge_date",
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
    "readmitted_30d",
    "synthetic_record",
}


def load_synthetic_csv(csv_path: Path | None = None) -> pd.DataFrame:
    """Load, validate, and deduplicate the synthetic CSV used for seeding MongoDB."""
    target_path: Path = csv_path or (settings.data_dir / "readmission_records.csv")

    if not target_path.is_file():
        raise FileNotFoundError(f"Dataset not found: {target_path}")

    records = pd.read_csv(target_path)

    missing_columns = REQUIRED_COLUMNS - set(records.columns)
    if missing_columns:
        raise ValueError(
            f"Dataset is missing required columns: {sorted(missing_columns)}"
        )

    if records.empty:
        raise ValueError("Dataset contains no records.")

    if records["patient_id"].isna().any() or records["discharge_date"].isna().any():
        raise ValueError("Dataset contains missing patient_id or discharge_date values.")

    if records[list(REQUIRED_COLUMNS)].isna().any().any():
        raise ValueError("Dataset contains missing values in required columns.")

    if not records["readmitted_30d"].isin([0, 1]).all():
        raise ValueError("readmitted_30d must contain only 0 or 1.")

    if not records["follow_up_scheduled"].isin([0, 1]).all():
        raise ValueError("follow_up_scheduled must contain only 0 or 1.")

    if (records["age"] < 0).any() or (records["length_of_stay_days"] < 1).any():
        raise ValueError("Dataset contains invalid age or length_of_stay_days values.")

    records = records.copy()
    records["patient_id"] = records["patient_id"].astype(str).str.strip()
    records["discharge_date"] = records["discharge_date"].astype(str).str.strip()
    records["synthetic_record"] = True
    records = records.drop_duplicates(
        subset=["patient_id", "discharge_date"],
        keep="first",
    ).reset_index(drop=True)

    return records


def seed_patient_records_from_csv(
    limit: int | None = None,
    csv_path: Path | None = None,
) -> tuple[int, int, int]:
    """
    Seed MongoDB patient_records idempotently from the synthetic CSV.
    Returns (inserted, existing, total_in_collection).
    """
    df = load_synthetic_csv(csv_path=csv_path)
    if limit is not None:
        df = df.head(limit)

    records = df.to_dict(orient="records")
    inserted, existing = bulk_upsert_patient_records(records)
    total = count_patient_records()

    log_audit_event(
        event_type="patient_records_seeded",
        resource_type="patient_records",
        status="success",
        metadata={"inserted": inserted, "existing": existing, "total": total},
    )
    return inserted, existing, total


def load_discharge_records() -> pd.DataFrame:
    """Load synthetic discharge records from MongoDB (single runtime source of truth)."""
    docs = list_patient_records()
    if not docs:
        raise ValueError("No synthetic patient records found in MongoDB.")

    records = pd.DataFrame(docs)
    missing_columns = REQUIRED_COLUMNS - set(records.columns)
    if missing_columns:
        raise ValueError(
            f"MongoDB patient_records is missing required columns: {sorted(missing_columns)}"
        )
    return records