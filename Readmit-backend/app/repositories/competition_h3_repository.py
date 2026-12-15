"""Idempotent MongoDB repository for the 5 approved Zenith H3 competition collections."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pymongo import ASCENDING, DESCENDING, UpdateOne

from app.core.database import database

H3_EVALUATIONS_COL = "competition_h3_evaluations"
H3_PREDICTIONS_COL = "competition_h3_predictions"
H3_PRIORITIZATION_COL = "competition_h3_prioritization"
H3_FAIRNESS_COL = "competition_h3_fairness_audits"
H3_INTERVENTIONS_COL = "competition_h3_interventions"


def ensure_competition_h3_indexes() -> None:
    """Create all H3 competition indexes idempotently without dropping existing collections."""
    evals = database[H3_EVALUATIONS_COL]
    evals.create_index([("model_version", ASCENDING), ("eval_type", ASCENDING)], unique=True, name="uniq_h3_eval_version")
    evals.create_index([("created_at", DESCENDING)], name="idx_h3_eval_created")

    preds = database[H3_PREDICTIONS_COL]
    preds.create_index(
        [("encounter_id", ASCENDING), ("model_version", ASCENDING), ("split", ASCENDING)],
        unique=True,
        name="uniq_h3_pred_encounter_model",
    )
    preds.create_index(
        [("split", ASCENDING), ("discharge_week_start", ASCENDING), ("risk_score", DESCENDING)],
        name="idx_h3_pred_week_score",
    )
    preds.create_index([("patient_id", ASCENDING)], name="idx_h3_pred_patient")

    prio = database[H3_PRIORITIZATION_COL]
    prio.create_index([("week_start", ASCENDING), ("encounter_id", ASCENDING)], unique=True, name="uniq_h3_prio_week_encounter")
    prio.create_index([("week_start", ASCENDING), ("rank", ASCENDING)], name="idx_h3_prio_week_rank")
    prio.create_index([("assigned_staff", ASCENDING), ("call_status", ASCENDING)], name="idx_h3_prio_staff_status")

    fair = database[H3_FAIRNESS_COL]
    fair.create_index([("audit_id", ASCENDING)], unique=True, name="uniq_h3_fairness_audit_id")
    fair.create_index([("created_at", DESCENDING)], name="idx_h3_fairness_created")

    ints = database[H3_INTERVENTIONS_COL]
    ints.create_index([("intervention_id", ASCENDING)], unique=True, name="uniq_h3_int_id")
    ints.create_index([("encounter_id", ASCENDING), ("created_at", DESCENDING)], name="idx_h3_int_encounter")
    ints.create_index([("week_start", ASCENDING), ("status", ASCENDING)], name="idx_h3_int_week_status")


def upsert_h3_evaluation(model_version: str, eval_type: str, payload: dict[str, Any]) -> None:
    now = datetime.now(timezone.utc)
    database[H3_EVALUATIONS_COL].update_one(
        {"model_version": model_version, "eval_type": eval_type},
        {"$set": {**payload, "model_version": model_version, "eval_type": eval_type, "updated_at": now},
         "$setOnInsert": {"created_at": now}},
        upsert=True,
    )


def get_latest_h3_evaluation() -> dict[str, Any] | None:
    return database[H3_EVALUATIONS_COL].find_one({}, {"_id": 0}, sort=[("updated_at", DESCENDING)])


def bulk_upsert_h3_predictions(rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    now = datetime.now(timezone.utc)
    ops = [
        UpdateOne(
            {
                "encounter_id": r["encounter_id"],
                "model_version": r["model_version"],
                "split": r["split"],
            },
            {"$set": {**r, "updated_at": now}, "$setOnInsert": {"created_at": now}},
            upsert=True,
        )
        for r in rows
    ]
    database[H3_PREDICTIONS_COL].bulk_write(ops, ordered=False)
    return len(ops)


def list_h3_predictions(
    split: str = "test",
    week_start: str | None = None,
    q: str | None = None,
    limit: int = 50,
    skip: int = 0,
) -> tuple[int, list[dict[str, Any]]]:
    query: dict[str, Any] = {"split": split}
    if week_start:
        query["discharge_week_start"] = week_start
    if q:
        rx = {"$regex": q.strip(), "$options": "i"}
        query["$or"] = [{"encounter_id": rx}, {"patient_id": rx}, {"department": rx}, {"primary_dx_code": rx}]
    col = database[H3_PREDICTIONS_COL]
    total = col.count_documents(query)
    docs = list(col.find(query, {"_id": 0}).sort("risk_score", DESCENDING).skip(skip).limit(limit))
    return total, docs


def get_h3_prediction_by_encounter(encounter_id: str) -> dict[str, Any] | None:
    return database[H3_PREDICTIONS_COL].find_one(
        {"encounter_id": encounter_id.strip().upper()},
        {"_id": 0},
        sort=[("updated_at", DESCENDING)],
    )


def bulk_upsert_h3_prioritization(rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    now = datetime.now(timezone.utc)
    ops = [
        UpdateOne(
            {"week_start": r["week_start"], "encounter_id": r["encounter_id"]},
            {
                "$set": {
                    "rank": r["rank"],
                    "patient_id": r["patient_id"],
                    "discharge_date": r["discharge_date"],
                    "department": r["department"],
                    "primary_dx_code": r["primary_dx_code"],
                    "primary_dx_desc": r["primary_dx_desc"],
                    "risk_score": r["risk_score"],
                    "risk_category": r["risk_category"],
                    "n_discharge_medications": r["n_discharge_medications"],
                    "followup_scheduled": r["followup_scheduled"],
                    "care_gaps": r["care_gaps"],
                    "missing_clinical_fields": r["missing_clinical_fields"],
                    "suggested_intervention": r["suggested_intervention"],
                    "recommended_interventions": r["recommended_interventions"],
                    "updated_at": now,
                },
                "$setOnInsert": {
                    "assigned_staff": r["assigned_staff"],
                    "call_status": r.get("call_status", "pending"),
                    "attempt_count": r.get("attempt_count", 0),
                    "created_at": now,
                },
            },
            upsert=True,
        )
        for r in rows
    ]
    database[H3_PRIORITIZATION_COL].bulk_write(ops, ordered=False)
    return len(ops)


def list_h3_weeks() -> list[str]:
    return sorted(database[H3_PRIORITIZATION_COL].distinct("week_start"))


def list_h3_prioritization_week(week_start: str, assigned_staff: str | None = None) -> list[dict[str, Any]]:
    query: dict[str, Any] = {"week_start": week_start}
    if assigned_staff:
        query["assigned_staff"] = assigned_staff
    return list(database[H3_PRIORITIZATION_COL].find(query, {"_id": 0}).sort("rank", ASCENDING))


def update_h3_prioritization_item(week_start: str, encounter_id: str, updates: dict[str, Any], increment_attempt: bool = False) -> dict[str, Any] | None:
    clean = {k: v for k, v in updates.items() if v is not None}
    clean["updated_at"] = datetime.now(timezone.utc)
    if increment_attempt:
        clean["last_contact_at"] = clean["updated_at"]
    update_doc: dict[str, Any] = {"$set": clean}
    if increment_attempt:
        update_doc["$inc"] = {"attempt_count": 1}
    return database[H3_PRIORITIZATION_COL].find_one_and_update(
        {"week_start": week_start, "encounter_id": encounter_id.strip().upper()},
        update_doc,
        projection={"_id": 0},
        return_document=True,
    )


def upsert_h3_fairness_audit(audit_id: str, payload: dict[str, Any]) -> None:
    now = datetime.now(timezone.utc)
    database[H3_FAIRNESS_COL].update_one(
        {"audit_id": audit_id},
        {"$set": {**payload, "audit_id": audit_id, "updated_at": now}, "$setOnInsert": {"created_at": now}},
        upsert=True,
    )


def get_latest_h3_fairness_audit() -> dict[str, Any] | None:
    return database[H3_FAIRNESS_COL].find_one({}, {"_id": 0}, sort=[("updated_at", DESCENDING)])


def insert_h3_intervention(doc: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    full = {
        **doc,
        "intervention_id": f"H3INT-{uuid4().hex[:10].upper()}",
        "status": "planned",
        "attempt_count": 0,
        "escalated": False,
        "created_at": now,
        "updated_at": now,
    }
    database[H3_INTERVENTIONS_COL].insert_one(full)
    full.pop("_id", None)
    return full


def list_h3_interventions(week_start: str | None = None, encounter_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    query: dict[str, Any] = {}
    if week_start:
        query["week_start"] = week_start
    if encounter_id:
        query["encounter_id"] = encounter_id.strip().upper()
    return list(database[H3_INTERVENTIONS_COL].find(query, {"_id": 0}).sort("created_at", DESCENDING).limit(limit))


def update_h3_intervention(intervention_id: str, updates: dict[str, Any], attempt_delta: int = 0) -> dict[str, Any] | None:
    clean = {k: v for k, v in updates.items() if v is not None}
    clean["updated_at"] = datetime.now(timezone.utc)
    update_op: dict[str, Any] = {"$set": clean}
    if attempt_delta > 0:
        update_op["$inc"] = {"attempt_count": attempt_delta}
    return database[H3_INTERVENTIONS_COL].find_one_and_update(
        {"intervention_id": intervention_id},
        update_op,
        projection={"_id": 0},
        return_document=True,
    )
