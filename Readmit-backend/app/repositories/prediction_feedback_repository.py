from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING

from app.core.database import database

COLLECTION_NAME = "prediction_feedback"


def ensure_prediction_feedback_indexes() -> None:
    """Create indexes on prediction_feedback idempotently."""
    collection = database[COLLECTION_NAME]
    collection.create_index(
        [("prediction_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_feedback_prediction_created",
    )
    collection.create_index(
        [("review_status", ASCENDING), ("created_at", DESCENDING)],
        name="idx_feedback_status_created",
    )
    collection.create_index(
        [("reviewer_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_feedback_reviewer_created",
    )


def _serialize(doc: dict) -> dict:
    serialized = dict(doc)
    serialized["id"] = str(serialized.pop("_id"))
    return serialized


def create_prediction_feedback(data: dict) -> dict:
    """Insert a new prediction feedback document."""
    now = datetime.now(timezone.utc)
    document = {
        **data,
        "review_status": "submitted",
        "created_at": now,
        "updated_at": now,
    }
    result = database[COLLECTION_NAME].insert_one(document)
    document["_id"] = result.inserted_id
    return _serialize(document)


def get_prediction_feedback_by_id(feedback_id: str) -> dict | None:
    """Fetch prediction feedback by ObjectId string."""
    try:
        oid = ObjectId(feedback_id)
    except InvalidId:
        return None
    doc = database[COLLECTION_NAME].find_one({"_id": oid})
    return _serialize(doc) if doc else None


def list_prediction_feedback(
    prediction_id: str | None = None,
    review_status: str | None = None,
    category: str | None = None,
    limit: int = 50,
    skip: int = 0,
) -> tuple[int, list[dict]]:
    """List prediction feedback with filters and pagination."""
    query: dict = {}
    if prediction_id is not None:
        query["prediction_id"] = prediction_id
    if review_status is not None:
        query["review_status"] = review_status
    if category is not None:
        query["category"] = category

    collection = database[COLLECTION_NAME]
    total = collection.count_documents(query)
    cursor = (
        collection.find(query)
        .sort("created_at", DESCENDING)
        .skip(skip)
        .limit(limit)
    )
    return total, [_serialize(doc) for doc in cursor]


def update_prediction_feedback_status(
    feedback_id: str,
    review_status: str,
    comments: str | None = None,
) -> dict | None:
    """Update review_status (and optional comments) on prediction feedback."""
    try:
        oid = ObjectId(feedback_id)
    except InvalidId:
        return None

    updates: dict = {
        "review_status": review_status,
        "updated_at": datetime.now(timezone.utc),
    }
    if comments is not None:
        updates["comments"] = comments

    doc = database[COLLECTION_NAME].find_one_and_update(
        {"_id": oid},
        {"$set": updates},
        return_document=True,
    )
    return _serialize(doc) if doc else None


def delete_prediction_feedback(feedback_id: str) -> bool:
    """Delete feedback by ObjectId string (used in isolated tests)."""
    try:
        oid = ObjectId(feedback_id)
    except InvalidId:
        return False
    result = database[COLLECTION_NAME].delete_one({"_id": oid})
    return result.deleted_count == 1
