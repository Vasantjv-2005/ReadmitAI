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


def get_patient_record(
    patient_id: str,
    discharge_date: str | None = None,
) -> dict | None:
    """Fetch a single synthetic patient record by patient_id (and optional discharge_date)."""
    query: dict = {"patient_id": patient_id}
    if discharge_date is not None:
        query["discharge_date"] = discharge_date
    return database[COLLECTION_NAME].find_one(query, {"_id": 0})


def list_patient_records(
    limit: int | None = None,
    skip: int = 0,
) -> list[dict]:
    """List synthetic patient records ordered by discharge_date descending."""
    cursor = (
        database[COLLECTION_NAME]
        .find({}, {"_id": 0})
        .sort("discharge_date", DESCENDING)
        .skip(skip)
    )
    if limit is not None:
        cursor = cursor.limit(limit)
    return list(cursor)


def count_patient_records() -> int:
    """Return total synthetic patient records in MongoDB."""
    return database[COLLECTION_NAME].count_documents({})


def delete_patient_record(patient_id: str, discharge_date: str) -> int:
    """Delete a synthetic patient record by composite key (used in tests)."""
    result = database[COLLECTION_NAME].delete_one(
        {"patient_id": patient_id, "discharge_date": discharge_date}
    )
    return result.deleted_count
