from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING

from app.core.database import database

COLLECTION_NAME = "prediction_results"


def ensure_prediction_indexes() -> None:
    """Create indexes on prediction_results idempotently."""
    collection = database[COLLECTION_NAME]
    collection.create_index([("created_at", DESCENDING)], name="idx_created_at_desc")
    collection.create_index(
        [("model_name", ASCENDING), ("created_at", DESCENDING)],
        name="idx_model_name_created_at",
    )


def insert_prediction_result(
    probability: float,
    model_name: str = "readmission_model_calibrated",
    model_version: str = "1.0.0",
    model_data_origin: str = "synthetic",
    data_quality_warnings: list[str] | None = None,
) -> str:
    """Insert a non-clinical prediction result document and return its string ID."""
    document = {
        "probability": float(probability),
        "model_name": model_name,
        "model_version": model_version,
        "model_data_origin": model_data_origin,
        "data_quality_warnings": data_quality_warnings or [],
        "created_at": datetime.now(timezone.utc),
    }
    result = database[COLLECTION_NAME].insert_one(document)
    return str(result.inserted_id)


def list_recent_predictions(limit: int = 20) -> list[dict]:
    """Return recent prediction result documents ordered by created_at descending."""
    cursor = (
        database[COLLECTION_NAME]
        .find()
        .sort("created_at", DESCENDING)
        .limit(limit)
    )
    results = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        results.append(doc)
    return results


def get_prediction_result_by_id(prediction_id: str) -> dict | None:
    """Fetch a prediction result document by ObjectId string."""
    try:
        oid = ObjectId(prediction_id)
    except InvalidId:
        return None
    doc = database[COLLECTION_NAME].find_one({"_id": oid})
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc
