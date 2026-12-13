import pandas as pd

from app.core.config import settings
from app.core.database import database
from app.schemas.call_list import (
    CallListItem,
    CallListResponse,
    NormalRecordItem,
    NormalRecordsResponse,
)
from app.services.data_service import load_discharge_records
from app.services.prediction_service import load_model


FEATURES = [
    "age",
    "prior_admissions_12m",
    "ed_visits_12m",
    "chronic_condition_count",
    "length_of_stay_days",
    "medication_count",
    "follow_up_scheduled",
    "sex",
    "payer",
    "discharge_disposition",
]


def build_call_list() -> CallListResponse:
    records = load_discharge_records().copy()

    # Parse dates and exclude records without a usable discharge date.
    records["discharge_date"] = pd.to_datetime(
        records["discharge_date"],
        errors="coerce",
    )
    records = records.dropna(subset=["discharge_date"])

    if records.empty:
        return CallListResponse(
            total_records_scored=0,
            list_limit=0,
            synthetic_data=True,
            data_notice=(
                "No records with valid discharge dates were available. "
                "This synthetic-data prototype is not for clinical use."
            ),
            items=[],
        )

    # Use the latest 7-day window represented in this dataset.
    latest_date = records["discharge_date"].max()
    window_start = latest_date - pd.Timedelta(days=6)

    weekly_records = records[
        records["discharge_date"].between(window_start, latest_date)
    ].copy()

    if weekly_records.empty:
        limit = 0
        items = []
    else:
        # Score only the model's trained feature columns.
        probabilities = load_model().predict_proba(
            weekly_records[FEATURES]
        )[:, 1]

        extra_cols = [c for c in ["patient_name", "disease_type"] if c in weekly_records.columns]
        ranked = weekly_records[
            ["patient_id", "discharge_date", *extra_cols]
        ].copy()
        ranked["probability"] = probabilities

        ranked = ranked.sort_values(
            ["probability", "discharge_date"],
            ascending=[False, False],
        )

        limit = min(settings.weekly_call_limit, len(ranked))
        top_records = ranked.head(limit)

        items = [
            CallListItem(
                patient_id=str(row.patient_id),
                patient_name=(
                    str(row.patient_name)
                    if hasattr(row, "patient_name") and pd.notna(row.patient_name)
                    else None
                ),
                disease_type=(
                    str(row.disease_type)
                    if hasattr(row, "disease_type") and pd.notna(row.disease_type)
                    else None
                ),
                discharge_date=row.discharge_date.strftime("%Y-%m-%d"),
                probability=float(row.probability),
                rank=rank,
            )
            for rank, row in enumerate(
                top_records.itertuples(index=False),
                start=1,
            )
        ]

    return CallListResponse(
        total_records_scored=len(weekly_records),
        list_limit=limit,
        synthetic_data=True,
        data_notice=(
            "Synthetic-data prototype ranking for the latest 7-day period "
            "represented in the dataset. Not a real patient call list "
            "and not for clinical use."
        ),
        items=items,
    )


def build_normal_records(threshold: float = 0.30, limit: int = 50) -> NormalRecordsResponse:
    """Return synthetic estimates and 7-day discharge records scoring below threshold (<30%)."""
    items: list[NormalRecordItem] = []

    pred_cursor = (
        database["prediction_results"]
        .find({"probability": {"$lt": threshold}})
        .sort("created_at", -1)
        .limit(limit)
    )
    for doc in pred_cursor:
        created = doc.get("created_at")
        date_str = created.strftime("%Y-%m-%d") if created else "—"
        items.append(
            NormalRecordItem(
                patient_id=f"EST-{str(doc['_id'])[-6:].upper()}",
                patient_name=str(doc.get("patient_name") or "Synthetic Estimate"),
                disease_type=(
                    str(doc["disease_type"])
                    if doc.get("disease_type")
                    else None
                ),
                discharge_date=date_str,
                probability=float(doc["probability"]),
                source="prediction_estimate",
            )
        )

    records = load_discharge_records().copy()
    records["discharge_date"] = pd.to_datetime(records["discharge_date"], errors="coerce")
    records = records.dropna(subset=["discharge_date"])
    if not records.empty:
        latest_date = records["discharge_date"].max()
        window_start = latest_date - pd.Timedelta(days=6)
        weekly = records[records["discharge_date"].between(window_start, latest_date)].copy()
        if not weekly.empty:
            probs = load_model().predict_proba(weekly[FEATURES])[:, 1]
            extra_cols = [c for c in ["patient_name", "disease_type"] if c in weekly.columns]
            weekly_sub = weekly[["patient_id", "discharge_date", *extra_cols]].copy()
            weekly_sub["probability"] = probs
            normal_weekly = weekly_sub[weekly_sub["probability"] < threshold].sort_values(
                ["discharge_date", "probability"], ascending=[False, False]
            )
            remaining = max(limit - len(items), 0)
            for row in normal_weekly.head(remaining).itertuples(index=False):
                pid = str(row.patient_id)
                pname = (
                    str(row.patient_name)
                    if hasattr(row, "patient_name") and pd.notna(row.patient_name)
                    else pid
                )
                dtype = (
                    str(row.disease_type)
                    if hasattr(row, "disease_type") and pd.notna(row.disease_type)
                    else None
                )
                items.append(
                    NormalRecordItem(
                        patient_id=pid,
                        patient_name=pname,
                        disease_type=dtype,
                        discharge_date=row.discharge_date.strftime("%Y-%m-%d"),
                        probability=float(row.probability),
                        source="patient_records",
                    )
                )

    return NormalRecordsResponse(
        threshold=threshold,
        total_normal_records=len(items),
        synthetic_data=True,
        data_notice="Synthetic records scoring below 30% estimated 30-day readmission risk.",
        items=items,
    )