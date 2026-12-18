from datetime import datetime, timezone
import re

from pymongo import ASCENDING, DESCENDING, UpdateOne

from app.core.database import database

COLLECTION_NAME = "patient_records"


def ensure_patient_indexes() -> None:
    """Create indexes on patient_records idempotently."""
    collection = database[COLLECTION_NAME]
    collection.create_index(
        [("patient_id", ASCENDING), ("discharge_date", ASCENDING)],
        unique=True,
        name="uniq_patient_discharge",
    )
    collection.create_index(
        [("discharge_date", DESCENDING)],
        name="idx_discharge_date_desc",
    )
    collection.create_index(
        [("patient_id", ASCENDING)],
        name="idx_patient_id_asc",
    )
    collection.create_index(
        [("patient_name", ASCENDING)],
        name="idx_patient_name_asc",
    )


def bulk_upsert_patient_records(records: list[dict]) -> tuple[int, int]:
    """
    Idempotently seed synthetic patient records without overwriting existing ones.
    Returns (inserted_count, existing_count).
    """
    if not records:
        return 0, 0

    operations = [
        UpdateOne(
            {
                "patient_id": record["patient_id"],
                "discharge_date": record["discharge_date"],
            },
            {"$setOnInsert": record},
            upsert=True,
        )
        for record in records
    ]
    result = database[COLLECTION_NAME].bulk_write(operations, ordered=False)
    inserted = result.upserted_count
    existing = len(records) - inserted
    return inserted, existing


def create_patient_record(record: dict) -> dict:
    """Insert a new patient record document and return it without _id."""
    now = datetime.now(timezone.utc)
    document = {
        **record,
        "created_at": now,
        "updated_at": now,
    }
    database[COLLECTION_NAME].insert_one(document)
    document.pop("_id", None)
    return document


def get_patient_record(
    patient_id: str,
    discharge_date: str | None = None,
) -> dict | None:
    """Fetch the latest synthetic patient record by patient_id (and optional discharge_date)."""
    query: dict = {"patient_id": patient_id}
    if discharge_date is not None:
        query["discharge_date"] = discharge_date
    return database[COLLECTION_NAME].find_one(
        query,
        {"_id": 0},
        sort=[("discharge_date", DESCENDING)],
    )


def _emergency_patient_ids() -> list[str]:
    try:
        return [
            str(pid)
            for pid in database["emergency_cases"].distinct("patient_id")
            if pid
        ]
    except Exception:
        return []


def list_patient_records(
    limit: int | None = None,
    skip: int = 0,
    search: str | None = None,
) -> list[dict]:
    """List synthetic patient records ordered by discharge_date descending (excluding emergency-queue patients)."""
    query: dict = {"emergency_only": {"$ne": True}}
    emg_pids = _emergency_patient_ids()
    if emg_pids:
        query["patient_id"] = {"$nin": emg_pids}
    if search and search.strip():
        pattern = re.escape(search.strip())
        query["$or"] = [
            {"patient_id": {"$regex": pattern, "$options": "i"}},
            {"patient_name": {"$regex": pattern, "$options": "i"}},
        ]

    cursor = (
        database[COLLECTION_NAME]
        .find(query, {"_id": 0})
        .sort([("discharge_date", DESCENDING), ("created_at", DESCENDING)])
        .skip(skip)
    )
    if limit is not None:
        cursor = cursor.limit(limit)
    return list(cursor)


def count_patient_records(search: str | None = None) -> int:
    """Return total synthetic patient records matching optional search (excluding emergency-queue patients)."""
    query: dict = {"emergency_only": {"$ne": True}}
    emg_pids = _emergency_patient_ids()
    if emg_pids:
        query["patient_id"] = {"$nin": emg_pids}
    if search and search.strip():
        pattern = re.escape(search.strip())
        query["$or"] = [
            {"patient_id": {"$regex": pattern, "$options": "i"}},
            {"patient_name": {"$regex": pattern, "$options": "i"}},
        ]
    return database[COLLECTION_NAME].count_documents(query)


def update_patient_record(patient_id: str, updates: dict) -> dict | None:
    """Update fields (e.g. patient_name, status) on all records for patient_id."""
    clean_updates = {k: v for k, v in updates.items() if v is not None}
    clean_updates["updated_at"] = datetime.now(timezone.utc)
    result = database[COLLECTION_NAME].update_many(
        {"patient_id": patient_id},
        {"$set": clean_updates},
    )
    if result.matched_count == 0:
        return None
    return get_patient_record(patient_id)


def delete_patient_record(patient_id: str, discharge_date: str | None = None) -> int:
    """Delete a synthetic patient record (used in tests)."""
    query: dict = {"patient_id": patient_id}
    if discharge_date is not None:
        query["discharge_date"] = discharge_date
    result = database[COLLECTION_NAME].delete_many(query)
    return result.deleted_count
