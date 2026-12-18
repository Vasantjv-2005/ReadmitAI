import re
from datetime import datetime, timezone
from uuid import uuid4

from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.core.database import database

COLLECTION_NAME = "emergency_cases"
COUNTERS_COLLECTION = "counters"


def ensure_emergency_indexes() -> None:
    """Create indexes on emergency_cases idempotently."""
    col = database[COLLECTION_NAME]
    col.create_index([("case_id", ASCENDING)], unique=True, name="uniq_emergency_case_id")
    col.create_index(
        [("idempotency_key", ASCENDING)],
        unique=True,
        partialFilterExpression={"idempotency_key": {"$type": "string"}},
        name="uniq_emergency_idempotency_key",
    )
    col.create_index([("patient_id", ASCENDING), ("created_at", DESCENDING)], name="idx_emg_patient_created")
    col.create_index([("status", ASCENDING), ("created_at", DESCENDING)], name="idx_emg_status_created")
    col.create_index([("clinical_priority", ASCENDING)], name="idx_emg_priority")
    col.create_index([("assigned_to", ASCENDING), ("status", ASCENDING)], name="idx_emg_assigned_status")
    col.create_index([("reported_at", DESCENDING)], name="idx_emg_reported_at")


def _next_emergency_case_id() -> str:
    """Atomically generate sequential EMG-XXXXXX case ID (starting at 51 to highlight overflow)."""
    counter = database[COUNTERS_COLLECTION].find_one_and_update(
        {"_id": "emergency_case_seq"},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    seq = int(counter.get("seq", 1))
    # Ensure distinct readable IDs even if counters reset in tests
    candidate = f"EMG-{seq:06d}"
    if database[COLLECTION_NAME].find_one({"case_id": candidate}, {"_id": 1}) is not None:
        candidate = f"EMG-{uuid4().hex[:6].upper()}"
    return candidate


def insert_emergency_case(doc: dict) -> tuple[dict, bool]:
    """
    Insert a new emergency case safely with idempotency support.
    Returns (document, idempotent_replay).
    """
    idem_key = doc.get("idempotency_key")
    if idem_key:
        existing = database[COLLECTION_NAME].find_one({"idempotency_key": idem_key}, {"_id": 0})
        if existing is not None:
            return existing, True

    now = datetime.now(timezone.utc)
    payload = {
        **doc,
        "case_id": doc.get("case_id") or _next_emergency_case_id(),
        "created_at": doc.get("created_at") or now,
        "updated_at": doc.get("updated_at") or now,
    }
    try:
        database[COLLECTION_NAME].insert_one(payload)
        payload.pop("_id", None)
        return payload, False
    except DuplicateKeyError:
        if idem_key:
            existing = database[COLLECTION_NAME].find_one({"idempotency_key": idem_key}, {"_id": 0})
            if existing is not None:
                return existing, True
        payload["case_id"] = f"EMG-{uuid4().hex[:6].upper()}"
        database[COLLECTION_NAME].insert_one(payload)
        payload.pop("_id", None)
        return payload, False


def get_emergency_case(case_id: str) -> dict | None:
    return database[COLLECTION_NAME].find_one({"case_id": case_id}, {"_id": 0})


def list_emergency_cases(
    *,
    patient_id: str | None = None,
    status_filter: str | None = None,
    priority: str | None = None,
    assigned_to: str | None = None,
    department: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    search: str | None = None,
    limit: int = 200,
) -> list[dict]:
    query: dict = {}
    if patient_id:
        query["patient_id"] = patient_id
    if status_filter:
        query["status"] = status_filter
    if priority:
        query["clinical_priority"] = priority
    if assigned_to:
        query["assigned_to"] = assigned_to
    if department and department.strip():
        query["assigned_department"] = {"$regex": re.escape(department.strip()), "$options": "i"}
    if date_from or date_to:
        dt_q: dict = {}
        if date_from:
            dt_q["$gte"] = date_from
        if date_to:
            dt_q["$lte"] = f"{date_to}T23:59:59.999999"
        query["reported_at"] = dt_q
    if search and search.strip():
        q = re.escape(search.strip())
        query["$or"] = [
            {"case_id": {"$regex": q, "$options": "i"}},
            {"patient_id": {"$regex": q, "$options": "i"}},
            {"patient_name": {"$regex": q, "$options": "i"}},
            {"reported_reason": {"$regex": q, "$options": "i"}},
            {"reporter_name": {"$regex": q, "$options": "i"}},
            {"assigned_to_name": {"$regex": q, "$options": "i"}},
            {"assigned_department": {"$regex": q, "$options": "i"}},
        ]

    return list(
        database[COLLECTION_NAME]
        .find(query, {"_id": 0})
        .sort("created_at", DESCENDING)
        .limit(limit)
    )


def update_emergency_case(case_id: str, set_fields: dict, push_fields: dict | None = None) -> dict | None:
    update_doc: dict = {"$set": {**set_fields, "updated_at": datetime.now(timezone.utc)}}
    if push_fields:
        update_doc["$push"] = push_fields
    return database[COLLECTION_NAME].find_one_and_update(
        {"case_id": case_id},
        update_doc,
        projection={"_id": 0},
        return_document=ReturnDocument.AFTER,
    )
