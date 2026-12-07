from datetime import datetime

from pymongo import DESCENDING

from app.core.database import database

PREDICTIONS_COLLECTION = "prediction_results"
AUDIT_COLLECTION = "audit_events"


def query_prediction_results(
    start_dt: datetime,
    end_dt: datetime,
    model_name: str | None = None,
    limit: int | None = None,
    skip: int = 0,
) -> list[dict]:
    """Query prediction_results within a UTC datetime range."""
    query: dict = {"created_at": {"$gte": start_dt, "$lte": end_dt}}
    if model_name is not None:
        query["model_name"] = model_name

    cursor = (
        database[PREDICTIONS_COLLECTION]
        .find(query)
        .sort("created_at", DESCENDING)
        .skip(skip)
    )
    if limit is not None:
        cursor = cursor.limit(limit)

    results = []
    for doc in cursor:
        item = dict(doc)
        item["id"] = str(item.pop("_id"))
        results.append(item)
    return results


def count_prediction_results(
    start_dt: datetime,
    end_dt: datetime,
    model_name: str | None = None,
) -> int:
    """Count prediction_results within a UTC datetime range."""
    query: dict = {"created_at": {"$gte": start_dt, "$lte": end_dt}}
    if model_name is not None:
        query["model_name"] = model_name
    return database[PREDICTIONS_COLLECTION].count_documents(query)


def count_monitoring_audit_events(
    start_dt: datetime,
    end_dt: datetime,
) -> tuple[int, int]:
    """
    Count prediction_failed and prediction_validation_failed audit events
    within a UTC datetime range.
    """
    base_time = {"created_at": {"$gte": start_dt, "$lte": end_dt}}
    prediction_failures = database[AUDIT_COLLECTION].count_documents(
        {**base_time, "event_type": "prediction_failed"}
    )
    validation_failures = database[AUDIT_COLLECTION].count_documents(
        {**base_time, "event_type": "prediction_validation_failed"}
    )
    return prediction_failures, validation_failures
