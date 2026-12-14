from app.core.database import database
from app.repositories.intervention_repository import get_intervention_history
from app.repositories.patient_repository import get_patient_record
from app.repositories.prediction_feedback_repository import list_prediction_feedback
from app.repositories.prediction_repository import list_predictions_for_patient
from app.repositories.visit_repository import list_visits_for_patient


def fetch_patient_journey_sources(patient_id: str) -> dict | None:
    """
    Retrieve all source records for a patient's longitudinal journey.
    Returns None if the patient_record does not exist.
    """
    patient = get_patient_record(patient_id)
    if patient is None:
        return None

    visits = list_visits_for_patient(patient_id, order="asc", limit=500)
    predictions = list_predictions_for_patient(patient_id, limit=500)
    interventions = get_intervention_history(patient_id, limit=500)

    pred_ids = {p["id"] for p in predictions}
    feedback: list[dict] = []
    if pred_ids:
        _, all_fb = list_prediction_feedback(limit=500)
        feedback = [fb for fb in all_fb if fb.get("prediction_id") in pred_ids]

    return {
        "patient": patient,
        "visits": visits,
        "predictions": predictions,
        "interventions": interventions,
        "feedback": feedback,
    }


def fetch_all_visits_grouped_by_patient(
    start_date: str | None = None,
    end_date: str | None = None,
    condition: str | None = None,
) -> list[dict]:
    """
    Aggregate patient_visits grouped by patient_id using MongoDB aggregation.
    Filters by optional visit_date range and recorded disease_type.
    """
    match_stage: dict = {}
    if start_date or end_date:
        date_filter: dict = {}
        if start_date:
            date_filter["$gte"] = start_date
        if end_date:
            date_filter["$lte"] = end_date
        match_stage["visit_date"] = date_filter
    if condition and condition.strip():
        match_stage["disease_type"] = {
            "$regex": condition.strip(),
            "$options": "i",
        }

    pipeline: list[dict] = []
    if match_stage:
        pipeline.append({"$match": match_stage})
    pipeline.extend(
        [
            {"$sort": {"visit_date": 1, "visit_number": 1}},
            {
                "$group": {
                    "_id": "$patient_id",
                    "patient_name": {"$last": "$patient_name"},
                    "visits": {"$push": "$$ROOT"},
                }
            },
            {"$sort": {"_id": 1}},
        ]
    )
    rows = list(database["patient_visits"].aggregate(pipeline))
    for row in rows:
        for v in row.get("visits", []):
            v.pop("_id", None)
    return rows


def fetch_patient_names_map(patient_ids: list[str]) -> dict[str, str]:
    if not patient_ids:
        return {}
    cursor = database["patient_records"].find(
        {"patient_id": {"$in": patient_ids}},
        {"_id": 0, "patient_id": 1, "patient_name": 1},
    )
    return {
        doc["patient_id"]: doc["patient_name"]
        for doc in cursor
        if doc.get("patient_id") and doc.get("patient_name")
    }


def fetch_interventions_for_patients(patient_ids: list[str]) -> dict[str, list[dict]]:
    if not patient_ids:
        return {}
    grouped: dict[str, list[dict]] = {}
    cursor = (
        database["interventions"]
        .find({"patient_id": {"$in": patient_ids}})
        .sort("created_at", 1)
    )
    for doc in cursor:
        item = dict(doc)
        item["id"] = str(item.pop("_id"))
        grouped.setdefault(item["patient_id"], []).append(item)
    return grouped


def fetch_latest_predictions_for_patients(patient_ids: list[str]) -> dict[str, float]:
    if not patient_ids:
        return {}
    latest: dict[str, float] = {}
    cursor = (
        database["prediction_results"]
        .find({"patient_id": {"$in": patient_ids}})
        .sort("created_at", -1)
    )
    for doc in cursor:
        pid = doc.get("patient_id")
        if pid and pid not in latest:
            latest[pid] = float(doc["probability"])
    return latest
