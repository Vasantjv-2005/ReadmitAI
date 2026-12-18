from datetime import date, datetime, timezone
from uuid import uuid4

from fastapi import HTTPException, status
import pandas as pd

from app.core.config import settings
from app.core.database import database
from app.repositories.audit_repository import log_audit_event
from app.repositories.intervention_repository import get_intervention_history
from app.repositories.patient_repository import get_patient_record, list_patient_records
from app.schemas.auth import UserResponse
from app.schemas.call_list import (
    AiPriorityDetailResponse,
    AiPriorityItem,
    AiPriorityQueueResponse,
    CallListItem,
    CallListResponse,
    NormalRecordItem,
    NormalRecordsResponse,
    PriorityCategory,
    PriorityContactAttemptRequest,
    PriorityContactAttemptResponse,
)
from app.services.data_service import load_discharge_records
from app.services.competition_h3_service import compute_call_schedule
from app.services.explanation_service import explain_prediction
from app.services.prediction_service import load_model


FEATURES = [
    "age",
    "prior_admissions_12m",
    "ed_visits_12m",
    "chronic_condition_count",
    "length_of_stay_days",
    "medication_count",
    "follow_up_scheduled",
    "sex",
    "payer",
    "discharge_disposition",
]


def build_call_list(page: int = 1) -> CallListResponse:
    records = load_discharge_records().copy()

    # Parse dates and exclude records without a usable discharge date.
    records["discharge_date"] = pd.to_datetime(
        records["discharge_date"],
        errors="coerce",
    )
    records = records.dropna(subset=["discharge_date"])

    if records.empty:
        return CallListResponse(
            total_records_scored=0,
            list_limit=0,
            synthetic_data=True,
            data_notice=(
                "No records with valid discharge dates were available. "
                "This synthetic-data prototype is not for clinical use."
            ),
            items=[],
            page=1,
            total_pages=1,
            total_eligible=0,
        )

    # Use the latest 7-day window represented in this dataset (refreshes weekly).
    latest_date = records["discharge_date"].max()
    window_start = latest_date - pd.Timedelta(days=6)
    week_start_str = window_start.strftime("%Y-%m-%d")
    week_end_str = latest_date.strftime("%Y-%m-%d")

    weekly_records = records[
        records["discharge_date"].between(window_start, latest_date)
    ].copy()

    if weekly_records.empty:
        limit = 0
        items = []
        total_pages = 1
        total_eligible = 0
        tier_label = "Critical & High Priority"
    else:
        # Score only the model's trained feature columns.
        probabilities = load_model().predict_proba(
            weekly_records[FEATURES]
        )[:, 1]

        extra_cols = [c for c in ["patient_name", "disease_type"] if c in weekly_records.columns]
        ranked = weekly_records[
            ["patient_id", "discharge_date", *extra_cols]
        ].copy()
        ranked["probability"] = probabilities

        ranked = ranked.sort_values(
            ["probability", "discharge_date"],
            ascending=[False, False],
        )

        # Exclude Low risk (< 30%) from the weekly call list; split into Page 1 (Critical & High) and Page 2 (Secondary / Moderate)
        ranked["pct"] = (ranked["probability"] * 100).round().astype(int)
        page_size = settings.weekly_call_limit
        crit_high = ranked[ranked["pct"] >= 60].copy()
        moderate = ranked[(ranked["pct"] >= 30) & (ranked["pct"] < 60)].copy()

        # Page 1 is strictly Critical & High (up to page_size).
        # Page 2+ shows any remaining High (> page_size) followed by Moderate (never Low).
        if len(crit_high) > page_size:
            secondary_pool = pd.concat([crit_high.iloc[page_size:], moderate], ignore_index=True)
        else:
            secondary_pool = moderate

        has_second_page = len(secondary_pool) > 0
        total_pages = (1 + max(1, (len(secondary_pool) + page_size - 1) // page_size)) if has_second_page else 1
        effective_page = min(max(page, 1), total_pages)

        if effective_page == 1:
            selected_df = crit_high.iloc[:page_size]
            rank_start = 1
            tier_label = "Week 1 · Critical & High Priority"
        else:
            sec_idx = effective_page - 2
            start_pos = sec_idx * page_size
            selected_df = secondary_pool.iloc[start_pos : start_pos + page_size]
            rank_start = len(crit_high.iloc[:page_size]) + start_pos + 1
            tier_label = "Second List · Next Priority (High / Moderate)"

        limit = min(page_size, len(selected_df))
        total_eligible = len(crit_high) + len(moderate)

        items = [
            CallListItem(
                patient_id=str(row.patient_id),
                patient_name=(
                    str(row.patient_name)
                    if hasattr(row, "patient_name") and pd.notna(row.patient_name)
                    else None
                ),
                disease_type=(
                    str(row.disease_type)
                    if hasattr(row, "disease_type") and pd.notna(row.disease_type)
                    else None
                ),
                discharge_date=row.discharge_date.strftime("%Y-%m-%d"),
                probability=float(row.probability),
                rank=rank,
            )
            for rank, row in enumerate(
                selected_df.itertuples(index=False),
                start=rank_start,
            )
        ]

    return CallListResponse(
        total_records_scored=len(weekly_records),
        list_limit=limit,
        synthetic_data=True,
        data_notice=(
            f"Weekly prioritization for {week_start_str} to {week_end_str} (auto-refreshes weekly). "
            "Page 1 prioritizes Critical & High risk only; Page 2 shows the secondary follow-up list."
        ),
        items=items,
        page=min(max(page, 1), total_pages) if not weekly_records.empty else 1,
        total_pages=total_pages if not weekly_records.empty else 1,
        total_eligible=total_eligible if not weekly_records.empty else 0,
        week_start=week_start_str,
        week_end=week_end_str,
        tier_label=tier_label,
    )


def build_normal_records(threshold: float = 0.30, limit: int = 50) -> NormalRecordsResponse:
    """Return synthetic estimates and 7-day discharge records scoring below threshold (<30%)."""
    items: list[NormalRecordItem] = []

    pred_cursor = (
        database["prediction_results"]
        .find({"probability": {"$lt": threshold}})
        .sort("created_at", -1)
        .limit(limit)
    )
    for doc in pred_cursor:
        created = doc.get("created_at")
        date_str = created.strftime("%Y-%m-%d") if created else "—"
        items.append(
            NormalRecordItem(
                patient_id=f"EST-{str(doc['_id'])[-6:].upper()}",
                patient_name=str(doc.get("patient_name") or "Synthetic Estimate"),
                disease_type=(
                    str(doc["disease_type"])
                    if doc.get("disease_type")
                    else None
                ),
                discharge_date=date_str,
                probability=float(doc["probability"]),
                source="prediction_estimate",
            )
        )

    records = load_discharge_records().copy()
    records["discharge_date"] = pd.to_datetime(records["discharge_date"], errors="coerce")
    records = records.dropna(subset=["discharge_date"])
    if not records.empty:
        latest_date = records["discharge_date"].max()
        window_start = latest_date - pd.Timedelta(days=6)
        weekly = records[records["discharge_date"].between(window_start, latest_date)].copy()
        if not weekly.empty:
            probs = load_model().predict_proba(weekly[FEATURES])[:, 1]
            extra_cols = [c for c in ["patient_name", "disease_type"] if c in weekly.columns]
            weekly_sub = weekly[["patient_id", "discharge_date", *extra_cols]].copy()
            weekly_sub["probability"] = probs
            normal_weekly = weekly_sub[weekly_sub["probability"] < threshold].sort_values(
                ["discharge_date", "probability"], ascending=[False, False]
            )
            remaining = max(limit - len(items), 0)
            for row in normal_weekly.head(remaining).itertuples(index=False):
                pid = str(row.patient_id)
                pname = (
                    str(row.patient_name)
                    if hasattr(row, "patient_name") and pd.notna(row.patient_name)
                    else pid
                )
                dtype = (
                    str(row.disease_type)
                    if hasattr(row, "disease_type") and pd.notna(row.disease_type)
                    else None
                )
                items.append(
                    NormalRecordItem(
                        patient_id=pid,
                        patient_name=pname,
                        disease_type=dtype,
                        discharge_date=row.discharge_date.strftime("%Y-%m-%d"),
                        probability=float(row.probability),
                        source="patient_records",
                    )
                )

    return NormalRecordsResponse(
        threshold=threshold,
        total_normal_records=len(items),
        synthetic_data=True,
        data_notice="Synthetic records scoring below 30% estimated 30-day readmission risk.",
        items=items,
    )


def _risk_category(probability: float) -> str:
    if probability >= 0.80:
        return "critical"
    if probability >= 0.60:
        return "high"
    if probability >= 0.30:
        return "moderate"
    return "low"


def _days_since(date_str: str | None) -> int:
    if not date_str:
        return 0
    try:
        d = date.fromisoformat(str(date_str)[:10])
        return max((datetime.now(timezone.utc).date() - d).days, 0)
    except ValueError:
        return 0


def _score_patient_priority(
    *,
    patient: dict,
    probability: float,
    prediction_date: str | None,
    interventions: list[dict],
    open_high_gaps: int,
    overdue_tasks: int,
) -> tuple[float, PriorityCategory, str, list[str], list[str], str, int, str | None, str | None]:
    """Apply approved prioritization policy using model risk + operational/clinical signals."""
    reasons: list[str] = []
    factors: list[str] = []

    pct = round(probability * 100)
    score = probability * 100.0
    if probability >= 0.50:
        reasons.append(f"High predicted 30-day readmission risk ({pct}%)")
    elif probability >= 0.30:
        reasons.append(f"Moderate predicted 30-day readmission risk ({pct}%)")
    else:
        reasons.append(f"Low predicted 30-day readmission risk ({pct}%)")

    prior_adm = int(patient.get("prior_admissions_12m") or 0)
    ed_visits = int(patient.get("ed_visits_12m") or 0)
    chronic = int(patient.get("chronic_condition_count") or 0)
    meds = int(patient.get("medication_count") or 0)
    los = int(patient.get("length_of_stay_days") or 1)

    if prior_adm >= 2:
        score += 8.0
        factors.append(f"{prior_adm} prior admissions (12m)")
        reasons.append(f"Frequent prior admissions ({prior_adm} in 12m)")
    if ed_visits >= 2:
        score += 6.0
        factors.append(f"{ed_visits} ED visits (12m)")
        reasons.append(f"Recent emergency utilization ({ed_visits} ED visits)")
    if chronic >= 3:
        score += 5.0
        factors.append(f"{chronic} chronic conditions")
    if meds >= 8:
        score += 4.0
        factors.append(f"Polypharmacy ({meds} medications)")
    if los >= 7:
        score += 3.0
        factors.append(f"Extended stay ({los} days)")
    if int(patient.get("follow_up_scheduled") or 0) == 0:
        score += 6.0
        factors.append("No follow-up scheduled at discharge")
        reasons.append("No post-discharge follow-up scheduled")

    days_out = _days_since(patient.get("discharge_date"))
    if days_out <= 7:
        score += 8.0
        reasons.append(f"Recently discharged ({days_out}d ago — critical transition window)")
    elif days_out <= 14:
        score += 4.0

    if overdue_tasks > 0:
        score += 15.0
        reasons.append(f"{overdue_tasks} overdue follow-up task(s)")
    if open_high_gaps > 0:
        score += 10.0
        reasons.append(f"{open_high_gaps} open high-severity care gap(s)")

    unsuccessful_attempts = 0
    last_contact_date: str | None = None
    next_followup_date: str | None = None
    followup_status = "pending"

    for iv in interventions:
        unsuccessful_attempts += int(iv.get("unsuccessful_attempts") or 0)
        outcome = str(iv.get("outcome") or "").lower()
        iv_status = str(iv.get("status") or "").lower()
        if outcome in {"no_answer", "voicemail"} and not iv.get("unsuccessful_attempts"):
            unsuccessful_attempts += 1
        if not last_contact_date and (iv.get("last_contact_date") or iv.get("updated_at") or iv.get("created_at")):
            raw_dt = iv.get("last_contact_date") or iv.get("updated_at") or iv.get("created_at")
            last_contact_date = raw_dt.isoformat()[:10] if isinstance(raw_dt, datetime) else str(raw_dt)[:10]
        if not next_followup_date and iv.get("next_followup_date"):
            next_followup_date = str(iv["next_followup_date"])[:10]
        if iv_status == "completed" or outcome in {"reached", "appointment_booked", "declined"}:
            if followup_status == "pending":
                followup_status = "completed"
        elif outcome in {"no_answer", "voicemail", "callback_requested"} and followup_status == "pending":
            followup_status = outcome

    if overdue_tasks > 0 and followup_status == "pending":
        followup_status = "overdue"

    if unsuccessful_attempts > 0:
        score += min(unsuccessful_attempts * 6.0, 18.0)
        reasons.append(f"{unsuccessful_attempts} previous unsuccessful contact attempt(s)")

    if followup_status == "completed":
        score = max(score - 35.0, 5.0)
        reasons.append("Follow-up contact completed")

    score = round(min(max(score, 0.0), 150.0), 1)

    if followup_status != "completed" and (
        probability >= 0.60 or score >= 70.0
    ):
        category: PriorityCategory = "CALL_FIRST"
        action = "Call first (Critical/High)" if probability >= 0.80 else "Call first"
    elif followup_status != "completed" and (score >= 40.0 or probability >= 0.30):
        category = "CALL_NEXT"
        action = "Call next"
    else:
        category = "CALL_LATER"
        action = "Routine follow-up" if probability < 0.30 else "Schedule follow-up"

    if not factors:
        factors.append(f"Age {patient.get('age', '—')} · {patient.get('discharge_disposition', 'home').replace('_', ' ')}")

    return (
        score,
        category,
        action,
        reasons,
        factors,
        followup_status,
        unsuccessful_attempts,
        last_contact_date,
        next_followup_date,
    )


def _evaluate_eligible_patients(limit: int = 200) -> list[dict]:
    """Load discharged patients from MongoDB, score with calibrated model, and enrich with queue signals."""
    docs = list_patient_records(limit=limit)
    discharged = [d for d in docs if d.get("status", "discharged") in {"discharged", "follow_up", "active"}]
    if not discharged:
        return []

    patient_ids = [d["patient_id"] for d in discharged]
    latest_pred_by_pid: dict[str, dict] = {}
    for pred in (
        database["prediction_results"]
        .find({"patient_id": {"$in": patient_ids}})
        .sort("created_at", -1)
    ):
        pid = pred.get("patient_id")
        if pid and pid not in latest_pred_by_pid:
            latest_pred_by_pid[pid] = pred

    unscored = [d for d in discharged if d["patient_id"] not in latest_pred_by_pid]
    if unscored:
        try:
            df = pd.DataFrame(unscored)[FEATURES]
            probs = load_model().predict_proba(df)[:, 1]
            for doc, prob in zip(unscored, probs):
                latest_pred_by_pid[doc["patient_id"]] = {
                    "probability": float(prob),
                    "created_at": None,
                }
        except Exception:
            pass

    interventions_by_pid: dict[str, list[dict]] = {}
    for iv in database["interventions"].find({"patient_id": {"$in": patient_ids}}).sort("created_at", -1):
        interventions_by_pid.setdefault(iv["patient_id"], []).append(iv)

    high_gaps_by_pid: dict[str, int] = {}
    for gap in database["care_gaps"].find({"patient_id": {"$in": patient_ids}, "status": "open", "severity": "high"}):
        high_gaps_by_pid[gap["patient_id"]] = high_gaps_by_pid.get(gap["patient_id"], 0) + 1

    overdue_by_pid: dict[str, int] = {}
    for task in database["care_followup_tasks"].find({"patient_id": {"$in": patient_ids}, "status": "overdue"}):
        overdue_by_pid[task["patient_id"]] = overdue_by_pid.get(task["patient_id"], 0) + 1

    evaluated: list[dict] = []
    seen_ids: set[str] = set()
    for doc in discharged:
        pid = doc["patient_id"]
        seen_ids.add(pid)
        pred_info = latest_pred_by_pid.get(pid)
        if not pred_info:
            continue
        prob = float(pred_info["probability"])
        raw_pred_dt = pred_info.get("created_at")
        pred_dt_str = (
            raw_pred_dt.isoformat()
            if isinstance(raw_pred_dt, datetime)
            else (str(raw_pred_dt) if raw_pred_dt else None)
        )
        ivs = interventions_by_pid.get(pid, [])
        (
            score,
            category,
            action,
            reasons,
            factors,
            followup_status,
            unsuccessful_attempts,
            last_contact_date,
            next_followup_date,
        ) = _score_patient_priority(
            patient=doc,
            probability=prob,
            prediction_date=pred_dt_str,
            interventions=ivs,
            open_high_gaps=high_gaps_by_pid.get(pid, 0),
            overdue_tasks=overdue_by_pid.get(pid, 0),
        )
        s_date_pt, s_label_pt, _ = compute_call_schedule(doc.get("discharge_date"), _risk_category(prob))
        evaluated.append(
            {
                "doc": doc,
                "probability": prob,
                "risk_category": _risk_category(prob),
                "prediction_date": pred_dt_str,
                "priority_score": score,
                "priority_category": category,
                "recommended_action": action,
                "priority_reasons": reasons,
                "contributing_factors": factors,
                "followup_status": followup_status,
                "unsuccessful_attempts": unsuccessful_attempts,
                "last_contact_date": last_contact_date,
                "next_followup_date": next_followup_date,
                "scheduled_call_date": next_followup_date or s_date_pt,
                "call_schedule_label": s_label_pt,
            }
        )

    # Include all H3 patients from competition_h3_prioritization and competition_h3_predictions
    try:
        h3_sources = [
            *list(database["competition_h3_prioritization"].find({}, {"_id": 0}).sort("risk_score", -1).limit(500)),
            *list(database["competition_h3_predictions"].find({}, {"_id": 0}).sort("risk_score", -1).limit(500)),
        ]
        for h3 in h3_sources:
            eid = str(h3.get("encounter_id") or h3.get("patient_id") or "").strip()
            if not eid or eid in seen_ids:
                continue
            seen_ids.add(eid)
            prob = float(h3.get("risk_score") or 0.0)
            pct = round(prob * 100)
            call_status = str(h3.get("call_status") or "pending").lower()
            if call_status in {"reached", "completed", "appointment_booked", "declined"}:
                fu_status = "completed"
            elif call_status in {"no_answer", "voicemail", "callback_requested", "overdue"}:
                fu_status = call_status
            else:
                fu_status = "pending"

            attempts = int(h3.get("call_attempts") or 0)
            drivers = [
                str(d.get("feature") or d) if isinstance(d, dict) else str(d)
                for d in (h3.get("top_drivers") or [])[:4]
            ]
            s_date, s_label, _ = compute_call_schedule(h3.get("discharge_date"), _risk_category(prob))
            sched_date = str(h3.get("scheduled_call_date") or s_date)[:10]
            sched_label = str(h3.get("call_schedule_label") or s_label)

            reasons = [f"H3 Model 30-day readmission risk ({pct}%)"]
            if h3.get("assigned_staff"):
                reasons.append(f"Assigned to {h3['assigned_staff']}")
            if attempts > 0:
                reasons.append(f"{attempts} prior call attempt(s)")
            reasons.append(f"Scheduled: {sched_label}")

            score = round(prob * 100.0 + min(attempts * 6.0, 18.0) - (35.0 if fu_status == "completed" else 0.0), 1)
            score = max(score, 0.0)
            if fu_status != "completed" and prob >= 0.60:
                cat: PriorityCategory = "CALL_FIRST"
                act = "Call first (Critical)" if prob >= 0.80 else "Call first"
            elif fu_status != "completed" and prob >= 0.30:
                cat = "CALL_NEXT"
                act = "Call next"
            else:
                cat = "CALL_LATER"
                act = "Routine follow-up" if prob < 0.30 else "Schedule follow-up"

            last_dt = h3.get("last_call_at") or h3.get("updated_at")
            last_contact_str = (
                last_dt.isoformat()[:10]
                if isinstance(last_dt, datetime)
                else (str(last_dt)[:10] if last_dt else None)
            )
            evaluated.append(
                {
                    "doc": {
                        "patient_id": eid,
                        "patient_name": h3.get("patient_name") or eid,
                        "disease_type": h3.get("primary_diagnosis") or h3.get("primary_dx_desc") or h3.get("department") or "H3 Cohort",
                        "discharge_date": str(h3.get("discharge_date") or h3.get("week_start") or "")[:10],
                        "primary_phone": h3.get("primary_phone"),
                        "alternate_phone": h3.get("alternate_phone"),
                        "email": h3.get("email"),
                    },
                    "probability": prob,
                    "risk_category": _risk_category(prob),
                    "prediction_date": str(h3.get("week_start") or h3.get("scored_at") or "")[:10] or None,
                    "priority_score": score,
                    "priority_category": cat,
                    "recommended_action": act,
                    "priority_reasons": reasons,
                    "contributing_factors": drivers or [str(h3.get("department") or "H3 Cohort")],
                    "followup_status": fu_status,
                    "unsuccessful_attempts": attempts,
                    "last_contact_date": last_contact_str,
                    "next_followup_date": sched_date,
                    "scheduled_call_date": sched_date,
                    "call_schedule_label": sched_label,
                    "assigned_staff": h3.get("assigned_staff"),
                }
            )
    except Exception:
        pass

    evaluated.sort(
        key=lambda x: (
            -x["probability"],
            {"CALL_FIRST": 0, "CALL_NEXT": 1, "CALL_LATER": 2}[x["priority_category"]],
            -x["priority_score"],
        )
    )

    # Divide active outreach across Week 1 (max 50: 2 Nurses + 1 Pharmacist) and Week 2 (next 50)
    active_slot = 0
    staff_cycle = (["Nurse 1"] * 20) + (["Nurse 2"] * 20) + (["Pharmacist"] * 10)
    for entry in evaluated:
        if entry["followup_status"] == "completed" or entry["probability"] < 0.30:
            entry["call_window"] = "Routine / Completed"
            if entry["followup_status"] != "completed" and entry["probability"] < 0.30:
                entry["priority_category"] = "CALL_LATER"
                entry["recommended_action"] = "Routine follow-up"
            continue
        active_slot += 1
        if active_slot <= 50:
            entry["call_window"] = "Week 1 (Within 1 week)"
            if not entry.get("assigned_staff"):
                entry["assigned_staff"] = staff_cycle[(active_slot - 1) % 50]
            if round(entry["probability"] * 100) >= 60:
                entry["priority_category"] = "CALL_FIRST"
                entry["recommended_action"] = "Call first · Week 1"
            else:
                entry["priority_category"] = "CALL_NEXT"
                entry["recommended_action"] = "Call next · Week 1"
        elif active_slot <= 100:
            entry["call_window"] = "Week 2 (Within 2 weeks)"
            if not entry.get("assigned_staff"):
                entry["assigned_staff"] = staff_cycle[(active_slot - 1) % 50]
            entry["priority_category"] = "CALL_NEXT"
            entry["recommended_action"] = "Call within 2 weeks"
        else:
            entry["call_window"] = "Week 3+ / Scheduled"
            entry["priority_category"] = "CALL_LATER"
            entry["recommended_action"] = "Schedule follow-up"

    return evaluated


def build_ai_priority_queue(
    *,
    priority_category: str | None = None,
    risk_category: str | None = None,
    call_window: str | None = None,
    discharge_from: str | None = None,
    discharge_to: str | None = None,
    followup_status: str | None = None,
    search: str | None = None,
    limit: int = 200,
) -> AiPriorityQueueResponse:
    """Build ranked AI Patient Risk Prediction & Prioritization queue."""
    evaluated = _evaluate_eligible_patients(limit=500)
    all_items: list[AiPriorityItem] = []
    for idx, entry in enumerate(evaluated, start=1):
        doc = entry["doc"]
        all_items.append(
            AiPriorityItem(
                patient_id=doc["patient_id"],
                patient_name=doc.get("patient_name"),
                disease_type=doc.get("disease_type"),
                discharge_date=str(doc.get("discharge_date") or ""),
                days_since_discharge=_days_since(doc.get("discharge_date")),
                probability=entry["probability"],
                risk_category=entry["risk_category"],
                prediction_date=entry["prediction_date"],
                priority_rank=idx,
                priority_score=entry["priority_score"],
                priority_category=entry["priority_category"],
                recommended_action=entry["recommended_action"],
                priority_reasons=entry["priority_reasons"],
                contributing_factors=entry["contributing_factors"],
                last_contact_date=entry["last_contact_date"],
                followup_status=entry["followup_status"],
                unsuccessful_attempts=entry["unsuccessful_attempts"],
                next_followup_date=entry["next_followup_date"],
                scheduled_call_date=entry.get("scheduled_call_date"),
                call_schedule_label=entry.get("call_schedule_label"),
                call_window=entry.get("call_window", "Week 1 (Within 1 week)"),
                assigned_staff=entry.get("assigned_staff"),
                primary_phone=doc.get("primary_phone"),
                alternate_phone=doc.get("alternate_phone"),
                email=doc.get("email"),
                clinical_urgency_note=(
                    "Readmission risk is a statistical estimate, not an emergency score. "
                    "Acute emergencies must follow clinical escalation protocols."
                ),
            )
        )

    filtered = all_items
    if priority_category:
        filtered = [i for i in filtered if i.priority_category == priority_category]
    if risk_category:
        if risk_category == "normal":
            filtered = [i for i in filtered if i.risk_category in {"low", "normal"}]
        else:
            filtered = [i for i in filtered if i.risk_category == risk_category]
    if call_window:
        filtered = [i for i in filtered if i.call_window.startswith(call_window)]
    if discharge_from:
        filtered = [i for i in filtered if i.discharge_date >= discharge_from]
    if discharge_to:
        filtered = [i for i in filtered if i.discharge_date <= discharge_to]
    if followup_status:
        filtered = [i for i in filtered if i.followup_status == followup_status]
    if search and search.strip():
        q = search.strip().lower()
        filtered = [
            i
            for i in filtered
            if q in i.patient_id.lower()
            or (i.patient_name and q in i.patient_name.lower())
            or (i.disease_type and q in i.disease_type.lower())
        ]

    return AiPriorityQueueResponse(
        total_eligible=len(all_items),
        call_first_count=sum(1 for i in all_items if i.priority_category == "CALL_FIRST"),
        call_next_count=sum(1 for i in all_items if i.priority_category == "CALL_NEXT"),
        call_later_count=sum(1 for i in all_items if i.priority_category == "CALL_LATER"),
        overdue_count=sum(1 for i in all_items if i.followup_status == "overdue"),
        week1_count=sum(1 for i in all_items if i.call_window.startswith("Week 1")),
        week2_count=sum(1 for i in all_items if i.call_window.startswith("Week 2")),
        week3_plus_count=sum(1 for i in all_items if not i.call_window.startswith("Week 1") and not i.call_window.startswith("Week 2")),
        weekly_capacity=50,
        items=filtered[:limit],
        policy_notice=(
            "Ranked by calibrated 30-day readmission risk, discharge recency, "
            "clinical complexity, overdue tasks, and prior contact attempts."
        ),
        clinical_safety_notice=(
            "Model predictions support care-team outreach prioritization only and do not "
            "replace clinical judgment or emergency triage."
        ),
    )


def get_ai_priority_detail(patient_id: str, current_user: UserResponse) -> AiPriorityDetailResponse:
    """Return full priority explanation, SHAP factors, contact details, and contact history."""
    queue = build_ai_priority_queue(limit=500)
    item = next((i for i in queue.items if i.patient_id == patient_id), None)
    patient = get_patient_record(patient_id)
    h3_doc = None
    if patient is None:
        h3_doc = (
            database["competition_h3_prioritization"].find_one({"encounter_id": patient_id}, {"_id": 0})
            or database["competition_h3_predictions"].find_one({"encounter_id": patient_id}, {"_id": 0})
        )
        if h3_doc is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient record not found.")

    if item is None:
        src = patient or h3_doc or {}
        prob = float(src.get("risk_score") or 0.0) if h3_doc else float(load_model().predict_proba(pd.DataFrame([{k: src[k] for k in FEATURES}]))[0, 1])
        item = AiPriorityItem(
            patient_id=patient_id,
            patient_name=src.get("patient_name"),
            disease_type=src.get("disease_type") or src.get("primary_diagnosis"),
            discharge_date=str(src.get("discharge_date") or ""),
            days_since_discharge=_days_since(src.get("discharge_date")),
            probability=prob,
            risk_category=_risk_category(prob),
            priority_rank=0,
            priority_score=round(prob * 100, 1),
            priority_category="CALL_FIRST" if prob >= 0.50 else ("CALL_NEXT" if prob >= 0.30 else "CALL_LATER"),
            recommended_action="Call first" if prob >= 0.50 else ("Call next" if prob >= 0.30 else "Routine follow-up"),
            priority_reasons=[f"Model-estimated 30-day readmission risk: {round(prob * 100)}%"],
            contributing_factors=[],
            primary_phone=src.get("primary_phone"),
            alternate_phone=src.get("alternate_phone"),
            email=src.get("email"),
            clinical_urgency_note="Statistical readmission estimate only; not an emergency score.",
        )

    shap_factors: list[dict] = []
    if patient is not None:
        try:
            expl = explain_prediction({k: patient[k] for k in FEATURES})
            shap_factors = list(expl.get("top_features") or expl.get("features") or [])
        except Exception:
            shap_factors = []
    elif h3_doc is not None:
        shap_factors = [
            {"feature": d.get("feature", "factor"), "contribution": d.get("contribution", 0)}
            if isinstance(d, dict)
            else {"feature": str(d), "contribution": 0.15}
            for d in (h3_doc.get("top_drivers") or [])
        ]

    ivs = get_intervention_history(patient_id, limit=50)
    tasks = list(
        database["care_followup_tasks"]
        .find({"patient_id": patient_id}, {"_id": 0})
        .sort("due_date", 1)
        .limit(20)
    )

    src_contact = patient or h3_doc or {}
    contact_details = {
        "patient_id": patient_id,
        "patient_name": src_contact.get("patient_name"),
        "primary_phone": src_contact.get("primary_phone"),
        "alternate_phone": src_contact.get("alternate_phone"),
        "email": src_contact.get("email"),
        "emergency_contact_name": src_contact.get("emergency_contact_name"),
        "emergency_contact_phone": src_contact.get("emergency_contact_phone"),
        "emergency_contact_relation": src_contact.get("emergency_contact_relation"),
        "current_address": src_contact.get("current_address"),
    }

    log_audit_event(
        event_type="ai_priority_detail_viewed",
        resource_type="patient_records",
        resource_id=patient_id,
        status="success",
        metadata={"actor_id": current_user.id, "actor_role": current_user.role},
    )

    return AiPriorityDetailResponse(
        item=item,
        shap_factors=shap_factors,
        contact_details=contact_details,
        intervention_history=ivs,
        followup_tasks=tasks,
        model_vs_clinical_notice=(
            "SHAP factors explain the statistical model output. Priority categories reflect "
            "approved operational policy. Final clinical decisions rest with the care team."
        ),
    )


def record_priority_contact_attempt(
    patient_id: str,
    payload: PriorityContactAttemptRequest,
    current_user: UserResponse,
) -> PriorityContactAttemptResponse:
    """Record a care-team contact attempt in interventions without dropping the patient from queue."""
    patient = get_patient_record(patient_id)
    h3_doc = None
    if patient is None:
        h3_doc = (
            database["competition_h3_prioritization"].find_one({"encounter_id": patient_id}, {"_id": 0})
            or database["competition_h3_predictions"].find_one({"encounter_id": patient_id}, {"_id": 0})
        )
        if h3_doc is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient record not found.")

    now = datetime.now(timezone.utc)
    today_str = now.date().isoformat()
    is_unsuccessful = payload.outcome in {"no_answer", "voicemail"}
    is_completed = payload.outcome in {"reached", "appointment_booked", "declined"}

    existing_ivs = get_intervention_history(patient_id, limit=20)
    prev_unsuccessful = sum(int(iv.get("unsuccessful_attempts") or 0) for iv in existing_ivs)
    new_unsuccessful = prev_unsuccessful + (1 if is_unsuccessful else 0)

    intervention_id = f"iv-{uuid4().hex[:10]}"
    iv_doc = {
        "id": intervention_id,
        "patient_id": patient_id,
        "intervention_type": "post_discharge_call",
        "status": "completed" if is_completed else "in_progress",
        "outcome": payload.outcome,
        "notes": payload.notes or f"Outreach attempt ({payload.outcome.replace('_', ' ')})",
        "last_contact_date": today_str,
        "next_followup_date": payload.next_followup_date,
        "unsuccessful_attempts": 1 if is_unsuccessful else 0,
        "completion_date": today_str if is_completed else None,
        "created_by": current_user.id,
        "created_at": now,
        "updated_at": now,
    }
    database["interventions"].insert_one(iv_doc)

    log_audit_event(
        event_type="priority_contact_recorded",
        resource_type="interventions",
        resource_id=intervention_id,
        status="success",
        metadata={
            "actor_id": current_user.id,
            "actor_role": current_user.role,
            "patient_id": patient_id,
            "outcome": payload.outcome,
        },
    )

    refreshed = build_ai_priority_queue(limit=200)
    matched = next((i for i in refreshed.items if i.patient_id == patient_id), None)

    return PriorityContactAttemptResponse(
        recorded=True,
        patient_id=patient_id,
        followup_status=matched.followup_status if matched else ("completed" if is_completed else payload.outcome),
        unsuccessful_attempts=matched.unsuccessful_attempts if matched else new_unsuccessful,
        last_contact_date=today_str,
        next_followup_date=payload.next_followup_date,
        priority_category=matched.priority_category if matched else "CALL_NEXT",
        priority_score=matched.priority_score if matched else 50.0,
        intervention_id=intervention_id,
    )