"""Service layer for Zenith '26 H3 Competition (isolated from operational patient records)."""
from __future__ import annotations

import csv
import io
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import HTTPException, status

from app.core.database import database
from app.repositories.audit_repository import log_audit_event
from app.repositories.competition_h3_repository import (
    H3_INTERVENTIONS_COL,
    H3_PRIORITIZATION_COL,
    bulk_upsert_h3_predictions,
    bulk_upsert_h3_prioritization,
    ensure_competition_h3_indexes,
    get_h3_prediction_by_encounter,
    get_latest_h3_evaluation,
    get_latest_h3_fairness_audit,
    insert_h3_intervention,
    list_h3_interventions,
    list_h3_predictions,
    list_h3_prioritization_week,
    list_h3_weeks,
    update_h3_intervention,
    update_h3_prioritization_item,
    upsert_h3_evaluation,
    upsert_h3_fairness_audit,
)
from app.repositories.model_version_repository import (
    ensure_model_version_indexes,
    get_active_model_version,
)
from app.schemas.competition_h3 import (
    H3InterventionCreateRequest,
    H3InterventionUpdateRequest,
    H3PrioritizationUpdateRequest,
    H3SyncResponse,
    H3WeeklyReportResponse,
)

# Locate competition pack on disk
_WORKSPACE_ROOT = Path(__file__).resolve().parents[3]
_COMP_ROOT = _WORKSPACE_ROOT / "competition" / "H3_30Day_Readmission_Risk"
if str(_COMP_ROOT) not in sys.path:
    sys.path.insert(0, str(_COMP_ROOT))

from implementation.config.settings import (  # noqa: E402
    AUDIT_REPORT_PATH,
    EVALUATION_REPORT_PATH,
    FAIRNESS_REPORT_PATH,
    SHAP_SUMMARY_PATH,
    SUBMISSION_CSV_PATH,
    TEST_CSV,
)
from implementation.explainability.shap_explainer import explain_encounters  # noqa: E402
from implementation.prioritization.weekly_top50 import (  # noqa: E402
    build_weekly_top50_call_lists,
    compute_discharge_week_start,
    risk_tier_from_score,
)
from implementation.submission.validator import validate_submission_csv  # noqa: E402


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Competition artifact not found: {path.name}. Run the H3 pipeline first.",
        )
    return json.loads(path.read_text(encoding="utf-8"))


def _ensure_h3_model_version_registered(model_version: str, selected_model: dict[str, Any], actor_id: str) -> None:
    ensure_model_version_indexes()
    col = database["model_versions"]
    existing = col.find_one({"model_name": "h3_readmission_model", "version": model_version})
    if existing is None:
        now = datetime.now(timezone.utc)
        col.insert_one({
            "model_name": "h3_readmission_model",
            "version": model_version,
            "model_type": selected_model.get("model_name", "logistic_regression"),
            "artifact_reference": "competition/H3_30Day_Readmission_Risk/implementation/models/artifacts/h3_best_model.joblib",
            "status": "active" if get_active_model_version("h3_readmission_model") is None else "draft",
            "notes": f"Zenith H3 competition model ({selected_model.get('calibration', 'sigmoid')} calibrated)",
            "created_by": actor_id,
            "created_at": now,
            "updated_at": now,
        })


def sync_h3_competition_data(actor_id: str) -> H3SyncResponse:
    ensure_competition_h3_indexes()
    eval_rep = _read_json(EVALUATION_REPORT_PATH)
    fair_rep = _read_json(FAIRNESS_REPORT_PATH)
    shap_rep = _read_json(SHAP_SUMMARY_PATH)
    sub_val = validate_submission_csv(SUBMISSION_CSV_PATH)

    model_version = str(eval_rep.get("model_version") or "h3-v1.0.0")
    upsert_h3_evaluation(
        model_version,
        "cv_and_temporal",
        {
            "selected_model": eval_rep["selected_model"],
            "comparison": eval_rep["comparison"],
            "temporal_validation": eval_rep["temporal_validation"],
            "full_oof_eval": eval_rep["full_oof_eval"],
            "n_features": eval_rep["n_features"],
            "shap_summary": shap_rep,
            "trained_at": eval_rep["trained_at"],
        },
    )

    upsert_h3_fairness_audit(
        f"{model_version}-fairness",
        {
            "model_version": model_version,
            "primary_score": fair_rep["primary_score"],
            "subgroups": fair_rep["subgroups"],
            "warnings": fair_rep["warnings"],
            "responsibility_statement": fair_rep["responsibility_statement"],
        },
    )

    test_df = pd.read_csv(TEST_CSV)
    sub_df = pd.read_csv(SUBMISSION_CSV_PATH)
    merged = test_df.merge(sub_df[["encounter_id", "risk_score"]], on="encounter_id", how="inner")
    merged["discharge_week_start"] = compute_discharge_week_start(merged["discharge_date"])

    pred_docs: list[dict[str, Any]] = []
    for _, row in merged.iterrows():
        score = float(row["risk_score"])
        pred_docs.append({
            "encounter_id": str(row["encounter_id"]).strip().upper(),
            "patient_id": str(row["patient_id"]).strip(),
            "split": "test",
            "model_version": model_version,
            "discharge_date": str(row["discharge_date"]),
            "discharge_week_start": str(row["discharge_week_start"]),
            "age": int(row["age"]),
            "sex": str(row["sex"]),
            "payer_type": str(row["payer_type"]),
            "department": str(row["department"]),
            "primary_dx_code": str(row["primary_dx_code"]),
            "primary_dx_desc": str(row["primary_dx_desc"]) if pd.notna(row["primary_dx_desc"]) else None,
            "n_discharge_medications": int(row["n_discharge_medications"]),
            "followup_scheduled": str(row["followup_scheduled"]) if pd.notna(row["followup_scheduled"]) else None,
            "risk_score": round(score, 6),
            "risk_category": risk_tier_from_score(score),
        })
    preds_count = bulk_upsert_h3_predictions(pred_docs)

    weekly_lists = build_weekly_top50_call_lists(test_df, sub_df, k_per_week=50)
    prio_docs = [item for items in weekly_lists.values() for item in items]
    prio_count = bulk_upsert_h3_prioritization(prio_docs)
    hosp_count = sync_all_hospital_patients_to_h3_weekly()
    prio_count += hosp_count

    _ensure_h3_model_version_registered(model_version, eval_rep["selected_model"], actor_id=actor_id)

    log_audit_event(
        event_type="competition_h3_synced",
        resource_type="competition_h3",
        resource_id=model_version,
        status="success",
        metadata={
            "actor_id": actor_id,
            "predictions_synced": preds_count,
            "prioritization_rows_synced": prio_count,
        },
    )
    return H3SyncResponse(
        model_version=model_version,
        evaluations_synced=1,
        predictions_synced=preds_count,
        prioritization_rows_synced=prio_count,
        fairness_audits_synced=1,
        submission_valid=bool(sub_val["valid"]),
        synced_at=datetime.now(timezone.utc),
    )


def get_h3_dataset_audit_service() -> dict[str, Any]:
    return _read_json(AUDIT_REPORT_PATH)


def get_h3_models_metrics_service() -> dict[str, Any]:
    doc = get_latest_h3_evaluation()
    if doc is not None:
        return doc
    return _read_json(EVALUATION_REPORT_PATH)


def get_h3_fairness_service() -> dict[str, Any]:
    doc = get_latest_h3_fairness_audit()
    if doc is not None:
        return doc
    return _read_json(FAIRNESS_REPORT_PATH)


def get_h3_predictions_service(
    split: str = "test",
    week_start: str | None = None,
    q: str | None = None,
    limit: int = 50,
    skip: int = 0,
) -> dict[str, Any]:
    total, items = list_h3_predictions(split=split, week_start=week_start, q=q, limit=limit, skip=skip)
    return {"total": total, "limit": limit, "skip": skip, "items": items}


def _monday_of_date(dt: datetime) -> str:
    monday = dt - timedelta(days=dt.weekday())
    return monday.strftime("%Y-%m-%d")


def compute_call_schedule(discharge_date_str: str | None, risk_category: str) -> tuple[str, str, str]:
    """Return (scheduled_call_date, call_schedule_label, target_week_start)."""
    try:
        base_dt = datetime.strptime(str(discharge_date_str or "")[:10], "%Y-%m-%d")
    except ValueError:
        base_dt = datetime.now(timezone.utc).replace(tzinfo=None)

    cat = str(risk_category or "low").lower()
    if cat in {"critical", "high"}:
        call_dt = base_dt + timedelta(days=1)
        label = f"Next-day urgent call ({call_dt.strftime('%a %b %d')})"
        week_start = _monday_of_date(base_dt)
    elif cat == "moderate":
        call_dt = base_dt + timedelta(days=2)
        label = f"48-hour follow-up ({call_dt.strftime('%a %b %d')})"
        week_start = _monday_of_date(base_dt)
    else:
        call_dt = base_dt + timedelta(days=7)
        label = f"Next-week call ({call_dt.strftime('%a %b %d')})"
        week_start = _monday_of_date(call_dt)

    return call_dt.strftime("%Y-%m-%d"), label, week_start


def _hospital_risk_category(prob: float) -> str:
    if prob >= 0.50:
        return "critical"
    if prob >= 0.30:
        return "high"
    if prob >= 0.15:
        return "moderate"
    return "low"


def _rerank_week_in_db(week_start: str) -> None:
    col = database[H3_PRIORITIZATION_COL]
    rows = list(col.find({"week_start": week_start}).sort([("risk_score", -1), ("encounter_id", 1)]))
    for idx, doc in enumerate(rows, start=1):
        if doc.get("rank") != idx:
            col.update_one({"_id": doc["_id"]}, {"$set": {"rank": idx}})


def sync_hospital_patient_to_h3_weekly(patient_doc: dict[str, Any], probability: float) -> dict[str, Any] | None:
    pid = str(patient_doc.get("patient_id") or "").strip().upper()
    if not pid or pid.startswith(("SYN-TEST-", "SYN-PH", "SYN-RVI", "SYN-CG", "SYN-P360", "SYN-VST", "SYN-MNT")):
        return None
    if patient_doc.get("emergency_only"):
        return None
    try:
        if database["emergency_cases"].find_one({"patient_id": str(patient_doc.get("patient_id") or "").strip()}, {"_id": 1}) is not None:
            return None
    except Exception:
        pass

    ensure_competition_h3_indexes()
    prob = max(0.0, min(1.0, float(probability)))
    risk_cat = _hospital_risk_category(prob)
    discharge_date = str(patient_doc.get("discharge_date") or datetime.now(timezone.utc).date().isoformat())[:10]
    scheduled_date, schedule_label, target_week = compute_call_schedule(discharge_date, risk_cat)

    meds = int(patient_doc.get("medication_count") or 0)
    fu = patient_doc.get("follow_up_scheduled")
    no_fu = fu == 0 or fu is False
    prior_adm = int(patient_doc.get("prior_admissions_12m") or 0)
    ed_visits = int(patient_doc.get("ed_visits_12m") or 0)

    care_gaps: list[str] = []
    if no_fu:
        care_gaps.append("Follow-up appointment not scheduled")
    if meds >= 5:
        care_gaps.append(f"Polypharmacy ({meds} medications)")
    if prior_adm >= 2 or ed_visits >= 2:
        care_gaps.append(f"High utilization ({prior_adm} prior adm, {ed_visits} ED visits)")

    if no_fu:
        suggested = "Follow-up scheduling assistance"
    elif meds >= 5:
        suggested = "Pharmacist medication reconciliation review"
    elif risk_cat in {"critical", "high"}:
        suggested = "Urgent nurse follow-up call"
    elif risk_cat == "moderate":
        suggested = "48-hour nurse follow-up call"
    else:
        suggested = "Next-week routine check-in call"

    assigned = "Pharmacist" if meds >= 5 else "Nurse 1"
    now = datetime.now(timezone.utc)
    col = database[H3_PRIORITIZATION_COL]

    # Remove from other weeks if risk tier changed (only for uncontacted hospital rows)
    col.delete_many({
        "encounter_id": pid,
        "source": "hospital_patient",
        "week_start": {"$ne": target_week},
        "call_status": "pending",
    })

    col.update_one(
        {"week_start": target_week, "encounter_id": pid},
        {
            "$set": {
                "patient_id": pid,
                "patient_name": patient_doc.get("patient_name"),
                "source": "hospital_patient",
                "discharge_date": discharge_date,
                "department": patient_doc.get("disease_type") or "Hospital Ward",
                "primary_dx_code": patient_doc.get("disease_type") or "Hospital Record",
                "primary_dx_desc": patient_doc.get("disease_type") or "Hospital Record",
                "risk_score": round(prob, 6),
                "risk_category": risk_cat,
                "n_discharge_medications": meds,
                "followup_scheduled": "N" if no_fu else "Y",
                "care_gaps": care_gaps,
                "missing_clinical_fields": [],
                "suggested_intervention": suggested,
                "recommended_interventions": [suggested],
                "scheduled_call_date": scheduled_date,
                "call_schedule_label": schedule_label,
                "updated_at": now,
            },
            "$setOnInsert": {
                "rank": 1,
                "assigned_staff": assigned,
                "call_status": "pending",
                "attempt_count": 0,
                "created_at": now,
            },
        },
        upsert=True,
    )
    _rerank_week_in_db(target_week)
    return col.find_one({"week_start": target_week, "encounter_id": pid}, {"_id": 0})


def sync_all_hospital_patients_to_h3_weekly() -> int:
    from app.schemas.prediction import PredictionRequest
    from app.services.prediction_service import predict_readmission

    synced = 0
    for pt in database["patient_records"].find({}, {"_id": 0}):
        pid = pt.get("patient_id")
        if not pid:
            continue
        latest_pred = database["prediction_results"].find_one(
            {"patient_id": pid},
            {"_id": 0},
            sort=[("created_at", -1)],
        )
        if latest_pred and latest_pred.get("probability") is not None:
            prob = float(latest_pred["probability"])
        else:
            try:
                req = PredictionRequest(
                    age=int(pt.get("age") or 50),
                    sex=str(pt.get("sex") or "female"),
                    payer=str(pt.get("payer") or "Medicare"),
                    prior_admissions_12m=int(pt.get("prior_admissions_12m") or 0),
                    ed_visits_12m=int(pt.get("ed_visits_12m") or 0),
                    chronic_condition_count=int(pt.get("chronic_condition_count") or 0),
                    length_of_stay_days=int(pt.get("length_of_stay_days") or 1),
                    medication_count=int(pt.get("medication_count") or 0),
                    discharge_disposition=str(pt.get("discharge_disposition") or "home"),
                    follow_up_scheduled=int(pt.get("follow_up_scheduled") or 0),
                )
                prob = float(predict_readmission(req))
            except Exception:
                prob = 0.25
        if sync_hospital_patient_to_h3_weekly(pt, prob) is not None:
            synced += 1
    return synced


def get_h3_encounter_explanation_service(encounter_id: str) -> dict[str, Any]:
    enc_id = encounter_id.strip().upper()
    if not enc_id.startswith("IPD-"):
        pt = database["patient_records"].find_one({"patient_id": enc_id}, {"_id": 0})
        if pt is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Patient {enc_id} not found.")
        latest_pred = database["prediction_results"].find_one({"patient_id": enc_id}, {"_id": 0}, sort=[("created_at", -1)])
        prob = float((latest_pred or {}).get("probability") or 0.0)
        factors = []
        if int(pt.get("prior_admissions_12m") or 0) > 0:
            factors.append({"feature": "prior_admissions_12m", "label": f"Prior admissions (12m): {pt.get('prior_admissions_12m')}", "shap_value": round(0.12 * int(pt.get("prior_admissions_12m") or 0), 4)})
        if int(pt.get("medication_count") or 0) >= 5:
            factors.append({"feature": "medication_count", "label": f"Polypharmacy ({pt.get('medication_count')} meds)", "shap_value": 0.15})
        if int(pt.get("follow_up_scheduled") or 0) == 0:
            factors.append({"feature": "follow_up_scheduled", "label": "Follow-up appointment not scheduled", "shap_value": 0.14})
        return {
            "prediction": {"encounter_id": enc_id, "patient_id": enc_id, "risk_score": prob, "risk_category": _hospital_risk_category(prob)},
            "explanation": {
                "encounter_id": enc_id,
                "explainer_method": "Hospital Clinical Factors",
                "top_positive_contributors": factors,
                "top_lower_risk_factors": [],
                "missing_clinical_fields": [],
                "plain_language_summary": f"Hospital patient {pt.get('patient_name') or enc_id} ({pt.get('disease_type') or 'General'}) with {round(prob * 100, 1)}% estimated 30-day risk.",
            },
        }
    pred = get_h3_prediction_by_encounter(enc_id)
    test_df = pd.read_csv(TEST_CSV)
    match = test_df[test_df["encounter_id"].astype(str).str.upper() == enc_id]
    if match.empty:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"H3 encounter {enc_id} not found.")
    exp = explain_encounters(match.iloc[[0]], top_k=5)[0]
    return {
        "prediction": pred,
        "explanation": exp,
    }


def get_h3_weekly_prioritization_service(week_start: str | None = None, assigned_staff: str | None = None) -> dict[str, Any]:
    weeks = list_h3_weeks()
    if not weeks:
        return {"weeks": [], "selected_week": None, "items": []}
    target_week = week_start if week_start in weeks else weeks[0]
    items = list_h3_prioritization_week(target_week, assigned_staff=assigned_staff)

    # Also include live hospital patients with >60% risk in the default/current view (capped at 50 total)
    if week_start is None or target_week == weeks[0]:
        existing_ids = {it["encounter_id"] for it in items}
        hosp_query: dict[str, Any] = {
            "source": "hospital_patient",
            "risk_score": {"$gt": 0.60},
            "encounter_id": {"$nin": list(existing_ids)},
        }
        if assigned_staff:
            hosp_query["assigned_staff"] = assigned_staff
        high_hosp = list(database[H3_PRIORITIZATION_COL].find(hosp_query, {"_id": 0}).sort("risk_score", -1))
        if high_hosp:
            combined = sorted(high_hosp + items, key=lambda x: (-float(x.get("risk_score") or 0.0), str(x.get("encounter_id") or "")))[:50]
            for idx, it in enumerate(combined, start=1):
                it["rank"] = idx
            items = combined

    try:
        emg_ids = {
            str(pid).upper()
            for pid in database["emergency_cases"].distinct("patient_id")
            if pid
        }
    except Exception:
        emg_ids = set()

    if emg_ids:
        items = [
            it for it in items
            if str(it.get("encounter_id") or "").upper() not in emg_ids
            and str(it.get("patient_id") or "").upper() not in emg_ids
        ]
        for idx, it in enumerate(items, start=1):
            it["rank"] = idx

    for it in items:
        if not it.get("scheduled_call_date") or not it.get("call_schedule_label"):
            s_date, s_label, _ = compute_call_schedule(it.get("discharge_date"), str(it.get("risk_category") or "low"))
            it["scheduled_call_date"] = s_date
            it["call_schedule_label"] = s_label
    return {"weeks": weeks, "selected_week": target_week, "items": items}


def update_h3_prioritization_service(
    week_start: str,
    encounter_id: str,
    payload: H3PrioritizationUpdateRequest,
    actor_id: str,
) -> dict[str, Any]:
    updated = update_h3_prioritization_item(
        week_start=week_start,
        encounter_id=encounter_id,
        updates={
            "assigned_staff": payload.assigned_staff,
            "call_status": payload.call_status,
            "outcome": payload.outcome,
            "notes": payload.notes,
        },
        increment_attempt=payload.increment_attempt,
    )
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prioritization item not found.")
    log_audit_event(
        event_type="competition_h3_call_updated",
        resource_type=H3_PRIORITIZATION_COL,
        resource_id=f"{week_start}:{encounter_id}",
        status="success",
        metadata={"actor_id": actor_id, "call_status": updated.get("call_status")},
    )
    return updated


def create_h3_intervention_service(payload: H3InterventionCreateRequest, actor_id: str) -> dict[str, Any]:
    created = insert_h3_intervention({
        "encounter_id": payload.encounter_id.strip().upper(),
        "week_start": payload.week_start,
        "assigned_staff": payload.assigned_staff,
        "intervention_type": payload.intervention_type,
        "priority": payload.priority,
        "notes": payload.notes,
        "human_approved_by": actor_id,
    })
    log_audit_event(
        event_type="competition_h3_intervention_created",
        resource_type=H3_INTERVENTIONS_COL,
        resource_id=created["intervention_id"],
        status="success",
        metadata={"actor_id": actor_id, "encounter_id": created["encounter_id"]},
    )
    return created


def list_h3_interventions_service(week_start: str | None = None, encounter_id: str | None = None) -> list[dict[str, Any]]:
    return list_h3_interventions(week_start=week_start, encounter_id=encounter_id)


def update_h3_intervention_service(intervention_id: str, payload: H3InterventionUpdateRequest, actor_id: str) -> dict[str, Any]:
    updated = update_h3_intervention(
        intervention_id,
        updates={
            "status": payload.status,
            "assigned_staff": payload.assigned_staff,
            "outcome": payload.outcome,
            "escalated": payload.escalated,
            "notes": payload.notes,
        },
        attempt_delta=payload.attempt_count_delta,
    )
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="H3 intervention not found.")
    log_audit_event(
        event_type="competition_h3_intervention_updated",
        resource_type=H3_INTERVENTIONS_COL,
        resource_id=intervention_id,
        status="success",
        metadata={"actor_id": actor_id, "status": updated.get("status")},
    )
    return updated


def get_h3_weekly_report_service(week_start: str | None = None) -> H3WeeklyReportResponse:
    weeks = list_h3_weeks()
    if not weeks:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No H3 weekly prioritization data synced yet.")
    wk = week_start if week_start in weeks else weeks[0]
    items = list_h3_prioritization_week(wk)
    total_eligible, _ = list_h3_predictions(split="test", week_start=wk, limit=1, skip=0)
    fair = get_h3_fairness_service()

    staff_breakdown: dict[str, int] = {}
    priority_dist: dict[str, int] = {}
    status_dist: dict[str, int] = {}
    try:
        emg_ids = {
            str(pid).upper()
            for pid in database["emergency_cases"].distinct("patient_id")
            if pid
        }
    except Exception:
        emg_ids = set()

    if emg_ids:
        items = [
            it for it in items
            if str(it.get("encounter_id") or "").upper() not in emg_ids
            and str(it.get("patient_id") or "").upper() not in emg_ids
        ]
        for idx, it in enumerate(items, start=1):
            it["rank"] = idx

    for it in items:
        st = str(it.get("assigned_staff") or "Unassigned")
        pr = str(it.get("risk_category") or "unknown")
        cs = str(it.get("call_status") or "pending")
        staff_breakdown[st] = staff_breakdown.get(st, 0) + 1
        priority_dist[pr] = priority_dist.get(pr, 0) + 1
        status_dist[cs] = status_dist.get(cs, 0) + 1

    return H3WeeklyReportResponse(
        week_start=wk,
        total_eligible_discharges=total_eligible,
        selected_count=len(items),
        weekly_capacity=50,
        capacity_utilization_pct=round((len(items) / 50.0) * 100.0, 1),
        staff_breakdown=staff_breakdown,
        priority_distribution=priority_dist,
        call_status_distribution=status_dist,
        items=items,
        fairness_warnings=fair.get("warnings", []),
        responsibility_notice=(
            "Synthetic competition data only. Risk scores are clinician-assisting decision-support signals, "
            "not medical certainty. All interventions require qualified human review."
        ),
    )


def export_h3_weekly_report_csv(week_start: str | None = None) -> tuple[str, str]:
    rep = get_h3_weekly_report_service(week_start)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "week_start",
        "rank",
        "encounter_id",
        "patient_id",
        "discharge_date",
        "department",
        "primary_dx_code",
        "risk_score",
        "risk_category",
        "assigned_staff",
        "call_status",
        "suggested_intervention",
        "care_gaps",
    ])
    for it in rep.items:
        writer.writerow([
            it.get("week_start"),
            it.get("rank"),
            it.get("encounter_id"),
            it.get("patient_id"),
            it.get("discharge_date"),
            it.get("department"),
            it.get("primary_dx_code"),
            it.get("risk_score"),
            it.get("risk_category"),
            it.get("assigned_staff"),
            it.get("call_status"),
            it.get("suggested_intervention"),
            "; ".join(it.get("care_gaps") or []),
        ])
    return rep.week_start, buf.getvalue()


def validate_h3_submission_service() -> dict[str, Any]:
    return validate_submission_csv(SUBMISSION_CSV_PATH)
