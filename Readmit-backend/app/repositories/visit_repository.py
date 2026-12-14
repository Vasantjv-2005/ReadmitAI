from datetime import datetime, timezone
from uuid import uuid4

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError

from app.core.database import database

COLLECTION_NAME = "patient_visits"


def ensure_patient_visit_indexes() -> None:
    """Create indexes on patient_visits idempotently."""
    collection = database[COLLECTION_NAME]
    collection.create_index(
        [("visit_id", ASCENDING)],
        unique=True,
        name="uniq_visit_id",
    )
    collection.create_index(
        [("patient_id", ASCENDING), ("visit_number", ASCENDING)],
        unique=True,
        name="uniq_patient_visit_number",
    )
    collection.create_index(
        [
            ("patient_id", ASCENDING),
            ("visit_date", DESCENDING),
            ("visit_number", DESCENDING),
        ],
        name="idx_patient_visit_date_desc",
    )
    collection.create_index(
        [("visit_date", DESCENDING), ("created_at", DESCENDING)],
        name="idx_visit_date_desc",
    )
    collection.create_index(
        [("patient_id", ASCENDING), ("idempotency_key", ASCENDING)],
        unique=True,
        partialFilterExpression={"idempotency_key": {"$type": "string"}},
        name="uniq_patient_idempotency_key",
    )


def _clean_doc(doc: dict | None) -> dict | None:
    if doc is None:
        return None
    cleaned = dict(doc)
    cleaned.pop("_id", None)
    return cleaned


def get_visit_by_id(visit_id: str) -> dict | None:
    doc = database[COLLECTION_NAME].find_one({"visit_id": visit_id}, {"_id": 0})
    return _clean_doc(doc)


def get_visit_by_idempotency_key(patient_id: str, idempotency_key: str) -> dict | None:
    doc = database[COLLECTION_NAME].find_one(
        {"patient_id": patient_id, "idempotency_key": idempotency_key},
        {"_id": 0},
    )
    return _clean_doc(doc)


def count_visits_for_patient(patient_id: str) -> int:
    return database[COLLECTION_NAME].count_documents({"patient_id": patient_id})


def get_latest_visit_for_patient(patient_id: str) -> dict | None:
    doc = database[COLLECTION_NAME].find_one(
        {"patient_id": patient_id},
        {"_id": 0},
        sort=[("visit_number", DESCENDING)],
    )
    return _clean_doc(doc)


def list_visits_for_patient(
    patient_id: str,
    order: str = "desc",
    limit: int = 100,
) -> list[dict]:
    direction = ASCENDING if order == "asc" else DESCENDING
    cursor = (
        database[COLLECTION_NAME]
        .find({"patient_id": patient_id}, {"_id": 0})
        .sort([("visit_number", direction), ("visit_date", direction)])
        .limit(limit)
    )
    return [dict(doc) for doc in cursor]


def list_recent_visits(
    limit: int = 50,
    skip: int = 0,
    patient_id: str | None = None,
    admission_status: str | None = None,
) -> tuple[int, list[dict]]:
    query: dict = {}
    if patient_id and patient_id.strip():
        query["patient_id"] = patient_id.strip()
    if admission_status and admission_status.strip():
        query["admission_status"] = admission_status.strip()

    collection = database[COLLECTION_NAME]
    total = collection.count_documents(query)
    cursor = (
        collection.find(query, {"_id": 0})
        .sort([("visit_date", DESCENDING), ("created_at", DESCENDING)])
        .skip(skip)
        .limit(limit)
    )
    return total, [dict(doc) for doc in cursor]


def insert_visit_with_sequence(
    patient_id: str,
    visit_payload: dict,
    idempotency_key: str | None = None,
) -> tuple[dict, bool]:
    """
    Insert a unique visit record for patient_id with monotonic visit_number.
    Returns (document, is_idempotent_replay).
    """
    if idempotency_key:
        existing = get_visit_by_idempotency_key(patient_id, idempotency_key)
        if existing is not None:
            return existing, True

    collection = database[COLLECTION_NAME]
    for _ in range(5):
        latest = get_latest_visit_for_patient(patient_id)
        next_number = (int(latest["visit_number"]) + 1) if latest else 1
        now = datetime.now(timezone.utc)
        visit_id = f"VIS-{uuid4().hex[:10].upper()}"

        doc = {
            **visit_payload,
            "visit_id": visit_id,
            "patient_id": patient_id,
            "visit_number": next_number,
            "created_at": now,
            "updated_at": now,
        }
        if idempotency_key:
            doc["idempotency_key"] = idempotency_key

        try:
            collection.insert_one(doc)
            doc.pop("_id", None)
            return doc, False
        except DuplicateKeyError:
            if idempotency_key:
                existing = get_visit_by_idempotency_key(patient_id, idempotency_key)
                if existing is not None:
                    return existing, True
            continue

    raise RuntimeError("Could not allocate a unique visit_number after retries.")


def get_visit_stats_for_patients(patient_ids: list[str]) -> dict[str, dict]:
    """Batch-aggregate visit counts and latest visit info from patient_visits."""
    if not patient_ids:
        return {}

    pipeline = [
        {"$match": {"patient_id": {"$in": patient_ids}}},
        {"$sort": {"visit_number": -1}},
        {
            "$group": {
                "_id": "$patient_id",
                "visit_count": {"$sum": 1},
                "latest_visit_date": {"$first": "$visit_date"},
                "current_admission_status": {"$first": "$admission_status"},
                "readmission_30d_count": {
                    "$sum": {"$cond": [{"$eq": ["$is_30d_readmission", True]}, 1, 0]}
                },
            }
        },
    ]
    stats: dict[str, dict] = {}
    for row in database[COLLECTION_NAME].aggregate(pipeline):
        pid = row["_id"]
        stats[pid] = {
            "visit_count": int(row.get("visit_count", 0)),
            "latest_visit_date": row.get("latest_visit_date"),
            "current_admission_status": row.get("current_admission_status"),
            "readmission_30d_count": int(row.get("readmission_30d_count", 0)),
        }
    return stats


def get_dashboard_visit_counts() -> dict[str, int]:
    """Compute unique patients, total visits, returning/new patients, and 30d readmissions."""
    unique_patients = len(database["patient_records"].distinct("patient_id"))
    visits_collection = database[COLLECTION_NAME]
    total_visits = visits_collection.count_documents({})
    readmissions_30d = visits_collection.count_documents({"is_30d_readmission": True})

    pipeline = [
        {"$group": {"_id": "$patient_id", "count": {"$sum": 1}}},
        {
            "$group": {
                "_id": None,
                "patients_with_visits": {"$sum": 1},
                "returning_patients": {
                    "$sum": {"$cond": [{"$gte": ["$count", 2]}, 1, 0]}
                },
                "single_visit_patients": {
                    "$sum": {"$cond": [{"$eq": ["$count", 1]}, 1, 0]}
                },
            }
        },
    ]
    agg = list(visits_collection.aggregate(pipeline))
    if agg:
        patients_with_visits = int(agg[0].get("patients_with_visits", 0))
        returning_patients = int(agg[0].get("returning_patients", 0))
        single_visit_patients = int(agg[0].get("single_visit_patients", 0))
    else:
        patients_with_visits = 0
        returning_patients = 0
        single_visit_patients = 0

    patients_without_visits = max(0, unique_patients - patients_with_visits)
    new_patients = single_visit_patients
    subsequent_visits = max(0, total_visits - patients_with_visits)

    return {
        "total_unique_patients": unique_patients,
        "total_hospital_visits": total_visits,
        "returning_patients": returning_patients,
        "new_patients": new_patients,
        "patients_without_visits": patients_without_visits,
        "subsequent_visits": subsequent_visits,
        "readmissions_30d": readmissions_30d,
    }


def delete_visits_for_patient(patient_id: str) -> int:
    """Delete synthetic visit records for cleanup in tests."""
    result = database[COLLECTION_NAME].delete_many({"patient_id": patient_id})
    return result.deleted_count
