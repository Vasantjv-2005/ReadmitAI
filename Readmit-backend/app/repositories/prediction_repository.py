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
    collection.create_index(
        [("patient_id", ASCENDING), ("created_at", DESCENDING)],
        sparse=True,
        name="idx_prediction_patient_created",
    )
    collection.create_index(
        [("visit_id", ASCENDING), ("created_at", DESCENDING)],
        sparse=True,
        name="idx_prediction_visit_created",
    )


def insert_prediction_result(
    probability: float,
    model_name: str = "readmission_model_calibrated",
    model_version: str = "1.0.0",
    model_data_origin: str = "synthetic",
    data_quality_warnings: list[str] | None = None,
    patient_name: str | None = None,
    disease_type: str | None = None,
    patient_id: str | None = None,
    visit_id: str | None = None,
) -> str:
    """Insert a non-clinical prediction result document and return its string ID."""
    prob = float(probability)
    document = {
        "probability": prob,
        "risk_tier": "normal" if prob < 0.30 else "priority",
        "model_name": model_name,
        "model_version": model_version,
        "model_data_origin": model_data_origin,
        "data_quality_warnings": data_quality_warnings or [],
        "created_at": datetime.now(timezone.utc),
    }
    if patient_id and patient_id.strip():
        document["patient_id"] = patient_id.strip()
    if visit_id and visit_id.strip():
        document["visit_id"] = visit_id.strip()
    if patient_name and patient_name.strip():
        document["patient_name"] = patient_name.strip()
    if disease_type and disease_type.strip():
        document["disease_type"] = disease_type.strip()
    result = database[COLLECTION_NAME].insert_one(document)
    return str(result.inserted_id)


def list_predictions_for_patient(patient_id: str, limit: int = 50) -> list[dict]:
    """Return prediction_results linked to patient_id ordered by created_at descending."""
    cursor = (
        database[COLLECTION_NAME]
        .find({"patient_id": patient_id})
        .sort("created_at", DESCENDING)
        .limit(limit)
    )
    results = []
    for doc in cursor:
        item = dict(doc)
        item["id"] = str(item.pop("_id"))
        results.append(item)
    return results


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
