from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING

from app.core.database import database

COLLECTION_NAME = "interventions"


def ensure_intervention_indexes() -> None:
    """Create indexes on interventions idempotently."""
    collection = database[COLLECTION_NAME]
    collection.create_index(
        [("patient_id", ASCENDING), ("discharge_date", ASCENDING)],
        name="idx_intervention_patient_discharge",
    )
    collection.create_index(
        [("status", ASCENDING), ("created_at", DESCENDING)],
        name="idx_intervention_status_created",
    )
    collection.create_index(
        [("outcome", ASCENDING), ("completion_date", DESCENDING)],
        name="idx_intervention_outcome_completion",
    )


def _serialize(doc: dict) -> dict:
    doc["id"] = str(doc.pop("_id"))
    return doc


def create_intervention(data: dict) -> dict:
    """Insert a new intervention document and return the serialized record."""
    now = datetime.now(timezone.utc)
    document = {
        **data,
        "created_at": now,
        "updated_at": now,
    }
    result = database[COLLECTION_NAME].insert_one(document)
    document["_id"] = result.inserted_id
    return _serialize(document)


def get_intervention(intervention_id: str) -> dict | None:
    """Fetch an intervention by ObjectId string."""
    try:
        oid = ObjectId(intervention_id)
    except InvalidId:
        return None
    doc = database[COLLECTION_NAME].find_one({"_id": oid})
    return _serialize(doc) if doc else None


def list_interventions(
    patient_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
) -> list[dict]:
    """List interventions filtered by optional patient_id and/or status."""
    query: dict = {}
    if patient_id is not None:
        query["patient_id"] = patient_id
    if status is not None:
        query["status"] = status

    cursor = (
        database[COLLECTION_NAME]
        .find(query)
        .sort("created_at", DESCENDING)
        .limit(limit)
    )
    return [_serialize(doc) for doc in cursor]


def update_intervention(intervention_id: str, updates: dict) -> dict | None:
    """Update status/notes on an intervention and return the updated record."""
    try:
        oid = ObjectId(intervention_id)
    except InvalidId:
        return None

    clean_updates = {k: v for k, v in updates.items() if v is not None}
    clean_updates["updated_at"] = datetime.now(timezone.utc)

    doc = database[COLLECTION_NAME].find_one_and_update(
        {"_id": oid},
        {"$set": clean_updates},
        return_document=True,
    )
    return _serialize(doc) if doc else None


def delete_intervention(intervention_id: str) -> bool:
    """Delete an intervention by ObjectId string (used in tests)."""
    try:
        oid = ObjectId(intervention_id)
    except InvalidId:
        return False
    result = database[COLLECTION_NAME].delete_one({"_id": oid})
    return result.deleted_count == 1


def get_intervention_history(patient_id: str, limit: int = 100) -> list[dict]:
    """Return intervention history for a synthetic patient ordered by created_at ascending."""
    cursor = (
        database[COLLECTION_NAME]
        .find({"patient_id": patient_id})
        .sort("created_at", ASCENDING)
        .limit(limit)
    )
    return [_serialize(doc) for doc in cursor]


def list_intervention_outcome_projections() -> list[dict]:
    """Return status, outcome, and intervention_type projections for summary aggregation."""
    cursor = database[COLLECTION_NAME].find(
        {},
        {"_id": 0, "status": 1, "outcome": 1, "intervention_type": 1},
    )
    return list(cursor)
