from datetime import date, datetime, timezone

from fastapi import HTTPException, status

from app.core.config import settings
from app.core.database import database
from app.repositories.audit_repository import log_audit_event
from app.repositories.care_gap_repository import (
    GAPS_COLLECTION,
    create_notification_dedup,
    get_care_gap_by_id,
    list_care_gaps,
    resolve_care_gap_doc,
    upsert_open_care_gap,
)
from app.repositories.discharge_followup_repository import (
    PLANS_COLLECTION,
    TASKS_COLLECTION,
    list_discharge_plans,
    list_followup_tasks,
    update_discharge_plan,
    update_followup_task,
)
from app.services.discharge_followup_service import generate_disease_diet_plan
from app.repositories.intervention_repository import get_intervention_history
from app.repositories.patient_repository import get_patient_record
from app.repositories.prediction_repository import list_predictions_for_patient
from app.repositories.visit_repository import count_visits_for_patient
from app.schemas.care_gap import (
    CareGapDetectResponse,
    CareGapOverviewResponse,
    CareGapResolveRequest,
    CareGapResponse,
    PatientCareGapSummaryResponse,
)

ACTIVITY_TO_GAP_CATEGORY = {
    "followup_appointment_scheduling": "missing_appointment",
    "post_discharge_phone_call": "overdue_followup_call",
    "medication_reconciliation_review": "incomplete_medication_review",
    "discharge_instruction_acknowledgement": "missing_discharge_acknowledgement",
}


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _iso_str(value) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _compute_priority(
    due_date_str: str | None,
    task_priority: str,
    latest_prob: float | None,
    visit_count: int,
    pending_interventions: int,
    today: date,
) -> tuple[str, str]:
    reasons: list[str] = []
    due_d = _parse_date(due_date_str)
    days_overdue = (today - due_d).days if due_d is not None else 0

    if days_overdue > 0:
        reasons.append(f"{days_overdue} day(s) overdue")
    elif due_d is not None and 0 <= (due_d - today).days <= settings.care_gap_approaching_days:
        reasons.append(f"due in {(due_d - today).days} day(s)")

    if task_priority == "high":
        reasons.append("clinically designated high-priority task")
    if latest_prob is not None and latest_prob >= 0.50:
        reasons.append(f"high latest risk score ({round(latest_prob * 100)}%)")
    if visit_count >= 2:
        reasons.append(f"repeat hospital visits ({visit_count} visits)")
    if pending_interventions > 0:
        reasons.append(f"{pending_interventions} pending intervention(s)")

    if (
        (days_overdue > 0 and task_priority == "high")
        or days_overdue >= 3
        or (latest_prob is not None and latest_prob >= 0.50 and days_overdue >= 0)
    ):
        severity = "high"
    elif (
        days_overdue > 0
        or task_priority == "medium"
        or (due_d is not None and (due_d - today).days <= settings.care_gap_approaching_days)
    ):
        severity = "medium"
    else:
        severity = "low"

    reason_text = "; ".join(reasons) if reasons else "routine follow-up documentation pending"
    return severity, reason_text


def run_care_gap_detection(
    actor_id: str = "system_scheduler",
    patient_id: str | None = None,
) -> CareGapDetectResponse:
    """
    Scan discharge_followups and care_followup_tasks to detect care gaps,
    update overdue task statuses, prioritize gaps, and emit deduplicated notifications.
    """
    today = date.today()
    today_str = today.isoformat()
    _, plans = list_discharge_plans(patient_id=patient_id, status="active", limit=500)
    _, tasks = list_followup_tasks(patient_id=patient_id, limit=1000)

    # Ensure every active discharge plan has a disease-specific post-discharge diet plan
    for plan in plans:
        if not plan.get("diet_plan"):
            pt_doc = get_patient_record(plan["patient_id"])
            dtype = (pt_doc or {}).get("disease_type") or plan.get("disease_type")
            diet_plan = generate_disease_diet_plan(dtype)
            update_discharge_plan(plan["plan_id"], {"diet_plan": diet_plan, "disease_type": dtype})
            plan["diet_plan"] = diet_plan
            plan["disease_type"] = dtype

    tasks_by_plan: dict[str, list[dict]] = {}
    for t in tasks:
        tasks_by_plan.setdefault(t["discharge_plan_id"], []).append(t)

    # Cache per-patient context
    patient_context: dict[str, dict] = {}

    def _ctx(pid: str) -> dict:
        if pid not in patient_context:
            preds = list_predictions_for_patient(pid, limit=1)
            latest_prob = float(preds[0]["probability"]) if preds else None
            vcount = count_visits_for_patient(pid)
            ints = get_intervention_history(pid, limit=50)
            pending_ints = sum(
                1 for i in ints if i.get("status") in {"pending", "in_progress", "unreachable"}
            )
            patient_context[pid] = {
                "latest_prob": latest_prob,
                "visit_count": vcount,
                "pending_interventions": pending_ints,
            }
        return patient_context[pid]

    newly_overdue = 0
    gaps_created = 0
    gaps_updated = 0
    notifications_created = 0
    detected_gaps: list[dict] = []

    def _record_gap(gap_payload: dict) -> None:
        nonlocal gaps_created, gaps_updated, notifications_created
        doc, created, updated = upsert_open_care_gap(gap_payload)
        if created:
            gaps_created += 1
            log_audit_event(
                event_type="care_gap_detected",
                resource_type=GAPS_COLLECTION,
                resource_id=doc["gap_id"],
                status="success",
                metadata={
                    "actor_id": actor_id,
                    "patient_id": doc["patient_id"],
                    "category": doc["gap_category"],
                    "severity": doc["severity"],
                },
            )
        elif updated:
            gaps_updated += 1

        if doc["severity"] in {"high", "medium"}:
            recipient = doc.get("assigned_staff_id") or actor_id
            if recipient and recipient != "system_scheduler":
                sev_label = "High-priority" if doc["severity"] == "high" else "CareGap"
                _, n_created = create_notification_dedup(
                    recipient_user_id=recipient,
                    category="high_priority_care_gap" if doc["severity"] == "high" else "care_gap_alert",
                    message=(
                        f"{sev_label} ({doc['gap_category'].replace('_', ' ')}): "
                        f"{doc['description']}"
                    ),
                    dedup_key=f"gap_alert:{doc['gap_id']}",
                    patient_id=doc["patient_id"],
                    related_task_id=doc.get("task_id"),
                    related_gap_id=doc["gap_id"],
                )
                if n_created:
                    notifications_created += 1
        detected_gaps.append(doc)

    # 1. Evaluate tasks (overdue, approaching, unassigned, incomplete required categories)
    for t in tasks:
        if t.get("status") in {"completed", "cancelled"}:
            continue
        pid = t["patient_id"]
        ctx = _ctx(pid)
        due_str = t.get("due_date")
        due_d = _parse_date(due_str)
        recipient = t.get("assigned_staff_id") or t.get("created_by") or actor_id

        # Mark task overdue if past due date
        if due_d is not None and due_d < today and t.get("status") in {"pending", "in_progress"}:
            update_followup_task(t["task_id"], {"status": "overdue"})
            t["status"] = "overdue"
            newly_overdue += 1
            if recipient and recipient != "system_scheduler":
                _, n_created = create_notification_dedup(
                    recipient_user_id=recipient,
                    category="task_overdue",
                    message=f"Follow-up task overdue (due {due_str}): {t['description']}",
                    dedup_key=f"overdue:{t['task_id']}",
                    patient_id=pid,
                    related_task_id=t["task_id"],
                )
                if n_created:
                    notifications_created += 1
        elif (
            due_d is not None
            and 0 <= (due_d - today).days <= settings.care_gap_approaching_days
            and recipient
            and recipient != "system_scheduler"
        ):
            _, n_created = create_notification_dedup(
                recipient_user_id=recipient,
                category="task_due_soon",
                message=f"Follow-up task approaching due date ({due_str}): {t['description']}",
                dedup_key=f"due_soon:{t['task_id']}:{due_str}",
                patient_id=pid,
                related_task_id=t["task_id"],
            )
            if n_created:
                notifications_created += 1

        sev, reason = _compute_priority(
            due_date_str=due_str,
            task_priority=t.get("priority", "medium"),
            latest_prob=ctx["latest_prob"],
            visit_count=ctx["visit_count"],
            pending_interventions=ctx["pending_interventions"],
            today=today,
        )

        # Unassigned task detection
        if not t.get("assigned_staff_id"):
            _record_gap(
                {
                    "patient_id": pid,
                    "patient_name": t.get("patient_name"),
                    "discharge_plan_id": t["discharge_plan_id"],
                    "task_id": t["task_id"],
                    "gap_category": "unassigned_followup_task",
                    "description": f"Follow-up task has no responsible staff member assigned: {t['description']} (assignment not recorded).",
                    "severity": sev,
                    "priority_reason": reason,
                    "detection_date": today_str,
                    "due_date": due_str,
                    "assigned_staff_id": None,
                    "assigned_staff_name": None,
                }
            )

        # Overdue / incomplete task gap detection
        cat = t.get("task_category", "")
        is_overdue = due_d is not None and due_d < today
        if is_overdue or cat in ACTIVITY_TO_GAP_CATEGORY:
            gap_cat = ACTIVITY_TO_GAP_CATEGORY.get(cat, "unresolved_followup_task")
            if is_overdue:
                desc = f"{t['description']} is overdue (due {due_str}; completion not recorded)."
            else:
                desc = f"{t['description']} remains pending (documentation not yet recorded)."
            if is_overdue or cat == "medication_reconciliation_review":
                _record_gap(
                    {
                        "patient_id": pid,
                        "patient_name": t.get("patient_name"),
                        "discharge_plan_id": t["discharge_plan_id"],
                        "task_id": t["task_id"],
                        "gap_category": gap_cat,
                        "description": desc,
                        "severity": sev,
                        "priority_reason": reason,
                        "detection_date": today_str,
                        "due_date": due_str,
                        "assigned_staff_id": t.get("assigned_staff_id"),
                        "assigned_staff_name": t.get("assigned_staff_name"),
                    }
                )

    # 2. Evaluate plans for missing required activities (where no task was even created)
    for plan in plans:
        pid = plan["patient_id"]
        ctx = _ctx(pid)
        plan_tasks = tasks_by_plan.get(plan["plan_id"], [])
        present_cats = {
            pt["task_category"]
            for pt in plan_tasks
            if pt.get("status") != "cancelled"
        }
        due_str = plan.get("followup_due_date")
        for req_act in plan.get("required_activities", []):
            if req_act not in present_cats:
                gap_cat = ACTIVITY_TO_GAP_CATEGORY.get(req_act, "unresolved_followup_task")
                sev, reason = _compute_priority(
                    due_date_str=due_str,
                    task_priority="high" if req_act in {"followup_appointment_scheduling", "medication_reconciliation_review"} else "medium",
                    latest_prob=ctx["latest_prob"],
                    visit_count=ctx["visit_count"],
                    pending_interventions=ctx["pending_interventions"],
                    today=today,
                )
                _record_gap(
                    {
                        "patient_id": pid,
                        "patient_name": plan.get("patient_name"),
                        "discharge_plan_id": plan["plan_id"],
                        "task_id": None,
                        "gap_category": gap_cat,
                        "description": f"Required activity '{req_act.replace('_', ' ')}' not recorded for discharge plan {plan['plan_id']}.",
                        "severity": sev,
                        "priority_reason": reason,
                        "detection_date": today_str,
                        "due_date": due_str,
                        "assigned_staff_id": plan.get("assigned_staff_id"),
                        "assigned_staff_name": plan.get("assigned_staff_name"),
                    }
                )

    # 3. Repeated care gaps across multiple discharge episodes for same patient
    _, all_gaps = list_care_gaps(patient_id=patient_id, limit=1000)
    by_pt_cat: dict[tuple[str, str], set[str]] = {}
    pt_latest_plan: dict[str, dict] = {}
    for g in all_gaps:
        if g.get("gap_category") == "repeated_care_gap":
            continue
        by_pt_cat.setdefault((g["patient_id"], g["gap_category"]), set()).add(
            g["discharge_plan_id"]
        )
        pt_latest_plan[g["patient_id"]] = g

    for (pid, gcat), plan_ids in by_pt_cat.items():
        if len(plan_ids) >= 2:
            sample = pt_latest_plan[pid]
            _record_gap(
                {
                    "patient_id": pid,
                    "patient_name": sample.get("patient_name"),
                    "discharge_plan_id": sample["discharge_plan_id"],
                    "task_id": None,
                    "gap_category": "repeated_care_gap",
                    "description": f"Repeated care gap observed: '{gcat.replace('_', ' ')}' across {len(plan_ids)} discharge episodes.",
                    "severity": "high",
                    "priority_reason": f"recurring gap across {len(plan_ids)} discharge episodes",
                    "detection_date": today_str,
                    "due_date": sample.get("due_date"),
                    "assigned_staff_id": sample.get("assigned_staff_id"),
                    "assigned_staff_name": sample.get("assigned_staff_name"),
                }
            )

    return CareGapDetectResponse(
        scanned_plans=len(plans),
        scanned_tasks=len(tasks),
        newly_overdue_tasks=newly_overdue,
        gaps_created=gaps_created,
        gaps_updated=gaps_updated,
        notifications_created=notifications_created,
        detected_at=datetime.now(timezone.utc),
        gaps=[CareGapResponse(**g) for g in detected_gaps],
    )


def resolve_care_gap(
    gap_id: str,
    payload: CareGapResolveRequest,
    actor_id: str,
) -> CareGapResponse:
    existing = get_care_gap_by_id(gap_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Care gap not found.",
        )
    updated = resolve_care_gap_doc(
        gap_id=gap_id,
        resolved_by=actor_id,
        resolution_notes=payload.resolution_notes,
    )
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Care gap not found.")

    log_audit_event(
        event_type="care_gap_resolved",
        resource_type=GAPS_COLLECTION,
        resource_id=gap_id,
        status="success",
        metadata={"actor_id": actor_id, "patient_id": updated["patient_id"]},
    )
    recipient = updated.get("assigned_staff_id") or actor_id
    create_notification_dedup(
        recipient_user_id=recipient,
        category="care_gap_resolved",
        message=f"Care gap resolved ({updated['gap_category'].replace('_', ' ')}).",
        dedup_key=f"resolved:{gap_id}",
        patient_id=updated["patient_id"],
        related_gap_id=gap_id,
    )
    return CareGapResponse(**updated)


def get_patient_care_gap_summary(patient_id: str) -> PatientCareGapSummaryResponse:
    patient = get_patient_record(patient_id)
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found.",
        )

    _, plans = list_discharge_plans(patient_id=patient_id, limit=100)
    _, tasks = list_followup_tasks(patient_id=patient_id, limit=200)
    _, gaps = list_care_gaps(patient_id=patient_id, limit=200)

    today_str = date.today().isoformat()
    progress = {"completed": 0, "pending": 0, "in_progress": 0, "overdue": 0, "cancelled": 0}
    for t in tasks:
        st = t.get("status", "pending")
        if st in {"pending", "in_progress"} and (t.get("due_date") or "") < today_str:
            st = "overdue"
        progress[st] = progress.get(st, 0) + 1

    # Repeated gap categories across discharge plans
    cat_plans: dict[str, set[str]] = {}
    for g in gaps:
        if g.get("gap_category") != "repeated_care_gap":
            cat_plans.setdefault(g["gap_category"], set()).add(g["discharge_plan_id"])
    repeated = [
        {"gap_category": cat, "episode_count": len(pids)}
        for cat, pids in cat_plans.items()
        if len(pids) >= 2
    ]

    timeline: list[dict] = []
    for p in plans:
        timeline.append(
            {
                "event_type": "discharge",
                "title": "Patient discharge recorded",
                "description": p.get("discharge_summary_ref") or "Discharge event",
                "timestamp": f"{p['discharge_date']}T08:00:00+00:00",
            }
        )
        timeline.append(
            {
                "event_type": "plan_created",
                "title": f"Follow-up plan created ({p['plan_id']})",
                "description": f"Assigned: {p.get('assigned_staff_name') or 'Unassigned'} · Due {p['followup_due_date']}",
                "timestamp": _iso_str(p["created_at"]),
            }
        )
    for t in tasks:
        timeline.append(
            {
                "event_type": "task_assigned",
                "title": f"Task: {t['description']}",
                "description": f"Status: {t['status']} · Due {t['due_date']}",
                "timestamp": _iso_str(t["created_at"]),
            }
        )
        if t.get("completion_date"):
            timeline.append(
                {
                    "event_type": "task_completed",
                    "title": f"Task completed: {t['description']}",
                    "description": t.get("completion_notes") or "Completed",
                    "timestamp": f"{t['completion_date']}T15:00:00+00:00",
                }
            )
    for g in gaps:
        timeline.append(
            {
                "event_type": "care_gap_detected",
                "title": f"Care gap detected ({g['severity']}): {g['gap_category'].replace('_', ' ')}",
                "description": g["description"],
                "timestamp": _iso_str(g["created_at"]),
            }
        )
        if g.get("resolution_date"):
            timeline.append(
                {
                    "event_type": "care_gap_resolved",
                    "title": f"Care gap resolved: {g['gap_category'].replace('_', ' ')}",
                    "description": g.get("resolution_notes") or "Resolved",
                    "timestamp": f"{g['resolution_date']}T17:00:00+00:00",
                }
            )

    timeline.sort(key=lambda e: e["timestamp"], reverse=True)

    return PatientCareGapSummaryResponse(
        patient_id=patient_id,
        patient_name=patient.get("patient_name"),
        latest_discharge_date=plans[0]["discharge_date"] if plans else patient.get("discharge_date"),
        discharge_plans=plans,
        tasks=tasks,
        task_progress=progress,
        care_gaps=[CareGapResponse(**g) for g in gaps],
        repeated_gap_categories=repeated,
        coordination_timeline=timeline,
        notice=(
            "CareGap AI monitors recorded discharge follow-up documentation only. "
            "'Not recorded' indicates missing system documentation rather than proof that care did not occur."
        ),
    )


def get_care_gap_overview(
    start_date: str | None = None,
    end_date: str | None = None,
    patient_id: str | None = None,
    assigned_staff_id: str | None = None,
    priority: str | None = None,
    task_status: str | None = None,
    category: str | None = None,
) -> CareGapOverviewResponse:
    _, all_gaps = list_care_gaps(
        patient_id=patient_id,
        severity=priority,
        gap_category=category,
        assigned_staff_id=assigned_staff_id,
        start_date=start_date,
        end_date=end_date,
        limit=1000,
    )
    _, all_tasks = list_followup_tasks(
        patient_id=patient_id,
        assigned_staff_id=assigned_staff_id,
        status=task_status,
        priority=priority,
        limit=1000,
    )

    today_str = date.today().isoformat()
    active_gaps = [g for g in all_gaps if g.get("status") == "open"]
    resolved_gaps = [g for g in all_gaps if g.get("status") == "resolved"]

    high = sum(1 for g in active_gaps if g.get("severity") == "high")
    med = sum(1 for g in active_gaps if g.get("severity") == "medium")
    low = sum(1 for g in active_gaps if g.get("severity") == "low")
    res_rate = round(len(resolved_gaps) / len(all_gaps) * 100, 1) if all_gaps else 0.0

    completed_t = sum(1 for t in all_tasks if t.get("status") == "completed")
    overdue_t = sum(
        1
        for t in all_tasks
        if t.get("status") == "overdue"
        or (t.get("status") in {"pending", "in_progress"} and (t.get("due_date") or "") < today_str)
    )
    pending_t = sum(
        1
        for t in all_tasks
        if t.get("status") in {"pending", "in_progress"} and (t.get("due_date") or "") >= today_str
    )
    due_today_t = sum(
        1
        for t in all_tasks
        if t.get("status") not in {"completed", "cancelled"} and t.get("due_date") == today_str
    )
    unassigned_t = sum(
        1
        for t in all_tasks
        if t.get("status") not in {"completed", "cancelled"} and not t.get("assigned_staff_id")
    )
    non_cancelled = [t for t in all_tasks if t.get("status") != "cancelled"]
    comp_rate = round(completed_t / len(non_cancelled) * 100, 1) if non_cancelled else 0.0

    cat_counts: dict[str, int] = {}
    for g in active_gaps:
        cat_counts[g["gap_category"]] = cat_counts.get(g["gap_category"], 0) + 1

    _, active_plans = list_discharge_plans(patient_id=patient_id, status="active", limit=200)
    patient_diet_plans: list[dict] = []
    for plan in active_plans:
        diet = plan.get("diet_plan")
        dtype = plan.get("disease_type")
        if not diet:
            pt_doc = get_patient_record(plan["patient_id"])
            dtype = (pt_doc or {}).get("disease_type") or dtype
            diet = generate_disease_diet_plan(dtype)
        patient_diet_plans.append(
            {
                "plan_id": plan["plan_id"],
                "patient_id": plan["patient_id"],
                "patient_name": plan.get("patient_name"),
                "disease_type": dtype or diet.get("condition"),
                "discharge_date": plan.get("discharge_date"),
                "followup_due_date": plan.get("followup_due_date"),
                "required_activities": plan.get("required_activities") or [],
                "diet_plan": diet,
            }
        )

    return CareGapOverviewResponse(
        total_active_gaps=len(active_gaps),
        high_priority_gaps=high,
        medium_priority_gaps=med,
        low_priority_gaps=low,
        resolved_gaps=len(resolved_gaps),
        care_gap_resolution_rate=res_rate,
        total_tasks=len(all_tasks),
        completed_tasks=completed_t,
        pending_tasks=pending_t,
        overdue_tasks=overdue_t,
        tasks_due_today=due_today_t,
        unassigned_tasks=unassigned_t,
        task_completion_rate=comp_rate,
        gaps_by_category=[
            {"category": k, "count": v}
            for k, v in sorted(cat_counts.items(), key=lambda kv: -kv[1])
        ],
        gaps_by_priority=[
            {"priority": "high", "count": high},
            {"priority": "medium", "count": med},
            {"priority": "low", "count": low},
        ],
        resolution_history=[CareGapResponse(**g) for g in resolved_gaps[:25]],
        patient_gaps=[CareGapResponse(**g) for g in active_gaps[:100]],
        patient_diet_plans=patient_diet_plans,
        denominator_definitions={
            "care_gap_resolution_rate": "resolved_gaps / total_gaps (open + resolved) matching active filters.",
            "task_completion_rate": "completed_tasks / total_non_cancelled_tasks matching active filters.",
        },
        synthetic_data=True,
        notice=(
            "CareGap AI metrics are computed from recorded MongoDB discharge_followups, "
            "care_followup_tasks, and care_gaps."
        ),
    )


def get_overdue_followups() -> dict:
    _, all_tasks = list_followup_tasks(limit=500)
    today_str = date.today().isoformat()
    overdue = [
        t
        for t in all_tasks
        if t.get("status") == "overdue"
        or (t.get("status") in {"pending", "in_progress"} and (t.get("due_date") or "") < today_str)
    ]
    upcoming = [
        t
        for t in all_tasks
        if t.get("status") in {"pending", "in_progress"} and (t.get("due_date") or "") >= today_str
    ]
    unassigned = [
        t
        for t in all_tasks
        if t.get("status") not in {"completed", "cancelled"} and not t.get("assigned_staff_id")
    ]
    return {
        "overdue_count": len(overdue),
        "upcoming_count": len(upcoming),
        "unassigned_count": len(unassigned),
        "overdue_tasks": overdue,
        "upcoming_tasks": upcoming,
        "unassigned_tasks": unassigned,
    }


def get_care_gap_trends() -> dict:
    _, all_gaps = list_care_gaps(limit=1000)
    _, all_tasks = list_followup_tasks(limit=1000)
    gap_by_day: dict[str, dict] = {}
    for g in all_gaps:
        d = g.get("detection_date") or ""
        if d:
            bucket = gap_by_day.setdefault(d, {"date": d, "detected": 0, "resolved": 0})
            bucket["detected"] += 1
        if g.get("resolution_date"):
            rd = g["resolution_date"]
            rb = gap_by_day.setdefault(rd, {"date": rd, "detected": 0, "resolved": 0})
            rb["resolved"] += 1

    task_by_day: dict[str, dict] = {}
    for t in all_tasks:
        dd = t.get("due_date") or ""
        if dd:
            tb = task_by_day.setdefault(dd, {"date": dd, "completed": 0, "overdue": 0})
            if t.get("status") == "completed":
                tb["completed"] += 1
            elif t.get("status") == "overdue":
                tb["overdue"] += 1

    return {
        "care_gap_trends": sorted(gap_by_day.values(), key=lambda x: x["date"]),
        "task_trends": sorted(task_by_day.values(), key=lambda x: x["date"]),
    }
