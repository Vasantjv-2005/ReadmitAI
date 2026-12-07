from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING

from app.core.database import database

COLLECTION_NAME = "model_versions"


def ensure_model_version_indexes() -> None:
    """Create indexes on model_versions idempotently."""
    collection = database[COLLECTION_NAME]
    collection.create_index(
        [("model_name", ASCENDING), ("version", ASCENDING)],
        unique=True,
        name="uniq_model_name_version",
    )
    collection.create_index(
        [("model_name", ASCENDING)],
        unique=True,
        partialFilterExpression={"status": "active"},
        name="uniq_active_model_per_name",
    )
    collection.create_index(
        [("status", ASCENDING), ("created_at", DESCENDING)],
        name="idx_model_status_created",
    )


def _serialize(doc: dict) -> dict:
    serialized = dict(doc)
    serialized["id"] = str(serialized.pop("_id"))
    return serialized


def create_model_version(data: dict) -> dict:
    """Insert a new model version document."""
    now = datetime.now(timezone.utc)
    activated_at = now if data.get("status") == "active" else None
    document = {
        **data,
        "created_at": now,
        "updated_at": now,
        "activated_at": activated_at,
    }
    result = database[COLLECTION_NAME].insert_one(document)
    document["_id"] = result.inserted_id
    return _serialize(document)


def get_model_version_by_id(version_id: str) -> dict | None:
    """Fetch a model version by ObjectId string."""
    try:
        oid = ObjectId(version_id)
    except InvalidId:
        return None
    doc = database[COLLECTION_NAME].find_one({"_id": oid})
    return _serialize(doc) if doc else None


def get_active_model_version(model_name: str) -> dict | None:
    """Fetch the currently active model version for model_name."""
    doc = database[COLLECTION_NAME].find_one(
        {"model_name": model_name, "status": "active"}
    )
    return _serialize(doc) if doc else None


def list_model_versions(
    model_name: str | None = None,
    status: str | None = None,
    limit: int = 50,
    skip: int = 0,
) -> tuple[int, list[dict]]:
    """List model versions with optional filters and pagination."""
    query: dict = {}
    if model_name is not None:
        query["model_name"] = model_name
    if status is not None:
        query["status"] = status

    collection = database[COLLECTION_NAME]
    total = collection.count_documents(query)
    cursor = (
        collection.find(query)
        .sort("created_at", DESCENDING)
        .skip(skip)
        .limit(limit)
    )
    return total, [_serialize(doc) for doc in cursor]


def deactivate_active_versions(model_name: str) -> int:
    """Deprecate any currently active version for model_name before activating another."""
    now = datetime.now(timezone.utc)
    result = database[COLLECTION_NAME].update_many(
        {"model_name": model_name, "status": "active"},
        {"$set": {"status": "deprecated", "updated_at": now}},
    )
    return result.modified_count


def update_model_version_status(
    version_id: str,
    status: str,
    notes: str | None = None,
) -> dict | None:
    """Update a model version's lifecycle status."""
    try:
        oid = ObjectId(version_id)
    except InvalidId:
        return None

    now = datetime.now(timezone.utc)
    updates: dict = {"status": status, "updated_at": now}
    if status == "active":
        updates["activated_at"] = now
    if notes is not None:
        updates["notes"] = notes

    doc = database[COLLECTION_NAME].find_one_and_update(
        {"_id": oid},
        {"$set": updates},
        return_document=True,
    )
    return _serialize(doc) if doc else None


def delete_model_version(version_id: str) -> bool:
    """Delete a model version by ObjectId string (used in isolated tests)."""
    try:
        oid = ObjectId(version_id)
    except InvalidId:
        return False
    result = database[COLLECTION_NAME].delete_one({"_id": oid})
    return result.deleted_count == 1
