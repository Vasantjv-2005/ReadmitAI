import pandas as pd

from app.core.config import settings
from app.schemas.call_list import CallListItem, CallListResponse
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

        ranked = weekly_records[
            ["patient_id", "discharge_date"]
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