from datetime import datetime, timezone
from uuid import uuid4

from pymongo import ASCENDING, DESCENDING

from app.core.database import database

COLLECTION_NAME = "data_import_jobs"


def ensure_data_import_job_indexes() -> None:
    """Create indexes on data_import_jobs idempotently."""
    collection = database[COLLECTION_NAME]
    collection.create_index(
        [("job_id", ASCENDING)],
        unique=True,
        name="uniq_import_job_id",
    )
    collection.create_index(
        [("status", ASCENDING), ("submitted_at", DESCENDING)],
        name="idx_import_job_status_submitted",
    )
    collection.create_index(
        [("submitted_at", DESCENDING)],
        name="idx_import_job_submitted_desc",
    )


def _serialize(doc: dict) -> dict:
    serialized = dict(doc)
    serialized["id"] = str(serialized.pop("_id"))
    return serialized


def create_data_import_job(
    dataset_label: str,
    source_type: str,
    triggered_by: str,
) -> dict:
    """Insert a new pending data import job document."""
    now = datetime.now(timezone.utc)
    document = {
        "job_id": f"IMP-{uuid4().hex[:12].upper()}",
        "dataset_label": dataset_label,
        "source_type": source_type,
        "status": "pending",
        "submitted_at": now,
        "started_at": None,
        "completed_at": None,
        "total_rows_read": 0,
        "inserted_count": 0,
        "existing_count": 0,
        "deduplicated_count": 0,
        "error_summary": None,
        "triggered_by": triggered_by,
        "updated_at": now,
    }
    result = database[COLLECTION_NAME].insert_one(document)
    document["_id"] = result.inserted_id
    return _serialize(document)


def get_data_import_job_by_job_id(job_id: str) -> dict | None:
    """Fetch an import job by its public job_id (e.g. IMP-...)."""
    doc = database[COLLECTION_NAME].find_one({"job_id": job_id})
    return _serialize(doc) if doc else None


def list_data_import_jobs(
    status: str | None = None,
    dataset_label: str | None = None,
    limit: int = 50,
    skip: int = 0,
) -> tuple[int, list[dict]]:
    """List data import jobs with optional status and dataset_label filters."""
    query: dict = {}
    if status is not None:
        query["status"] = status
    if dataset_label is not None:
        query["dataset_label"] = dataset_label

    collection = database[COLLECTION_NAME]
    total = collection.count_documents(query)
    cursor = (
        collection.find(query)
        .sort("submitted_at", DESCENDING)
        .skip(skip)
        .limit(limit)
    )
    return total, [_serialize(doc) for doc in cursor]


def update_data_import_job(job_id: str, updates: dict) -> dict | None:
    """Update status, timestamps, counts, or safe error_summary on an import job."""
    now = datetime.now(timezone.utc)
    clean_updates = {k: v for k, v in updates.items() if v is not None}
    clean_updates["updated_at"] = now

    if clean_updates.get("status") == "running":
        clean_updates.setdefault("started_at", now)
    elif clean_updates.get("status") in {"completed", "failed"}:
        clean_updates.setdefault("completed_at", now)

    doc = database[COLLECTION_NAME].find_one_and_update(
        {"job_id": job_id},
        {"$set": clean_updates},
        return_document=True,
    )
    return _serialize(doc) if doc else None


def delete_data_import_job(job_id: str) -> bool:
    """Delete an import job by job_id (used in isolated tests)."""
    result = database[COLLECTION_NAME].delete_one({"job_id": job_id})
    return result.deleted_count == 1
