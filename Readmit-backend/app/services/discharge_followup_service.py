from datetime import date

from fastapi import HTTPException, status
from pymongo.errors import DuplicateKeyError

from app.repositories.audit_repository import log_audit_event
from app.repositories.care_gap_repository import (
    create_notification_dedup,
    resolve_open_gaps_for_task,
)
from app.repositories.discharge_followup_repository import (
    get_discharge_plan_by_event,
    get_discharge_plan_by_id,
    get_followup_task_by_id,
    insert_discharge_plan,
    insert_followup_task,
    list_discharge_plans,
    list_followup_tasks,
    update_discharge_plan,
    update_followup_task,
)
from app.repositories.patient_repository import get_patient_record
from app.repositories.user_repository import get_user_by_id
from app.repositories.visit_repository import get_visit_by_id, list_visits_for_patient
from app.schemas.discharge_followup import (
    CareFollowupTaskCompleteRequest,
    CareFollowupTaskCreate,
    CareFollowupTaskResponse,
    CareFollowupTaskUpdate,
    DischargeFollowupCreate,
    DischargeFollowupResponse,
    DischargeFollowupUpdate,
)

CATEGORY_DEFAULT_DESCRIPTIONS = {
    "followup_appointment_scheduling": "Schedule post-discharge follow-up appointment",
    "post_discharge_phone_call": "Complete post-discharge follow-up telephone call",
    "medication_reconciliation_review": "Complete post-discharge medication reconciliation review",
    "discharge_instruction_acknowledgement": "Confirm discharge instruction acknowledgement",
    "specialist_followup_coordination": "Coordinate specialist follow-up",
    "laboratory_diagnostic_followup": "Review pending laboratory or diagnostic follow-up",
    "patient_education_followup": "Deliver post-discharge patient education follow-up",
    "custom_clinician_task": "Clinician-defined follow-up activity",
}


def _resolve_staff_name(staff_id: str | None) -> str | None:
    if not staff_id:
        return None
    user = get_user_by_id(staff_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assigned staff member not found.",
        )
    return user.get("name")


def _compute_is_overdue(doc: dict, today_str: str | None = None) -> bool:
    if doc.get("status") in {"completed", "cancelled"}:
        return False
    today = today_str or date.today().isoformat()
    due = doc.get("due_date") or ""
    return bool(due and due < today)


def _to_plan_response(doc: dict) -> DischargeFollowupResponse:
    return DischargeFollowupResponse(**doc)


def _to_task_response(doc: dict, idempotent_replay: bool = False) -> CareFollowupTaskResponse:
    is_overdue = _compute_is_overdue(doc)
    effective_status = (
        "overdue"
        if is_overdue and doc.get("status") in {"pending", "in_progress"}
        else doc["status"]
    )
    return CareFollowupTaskResponse(
        **{**doc, "status": effective_status},
        is_overdue=is_overdue,
        idempotent_replay=idempotent_replay,
    )


def create_discharge_plan(
    payload: DischargeFollowupCreate,
    actor_id: str,
) -> DischargeFollowupResponse:
    patient = get_patient_record(payload.patient_id)
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found.",
        )

    # Ensure a real discharge has been recorded
    if payload.visit_id:
        visit = get_visit_by_id(payload.visit_id)
        if visit is None or visit.get("patient_id") != payload.patient_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Associated visit record not found for this patient.",
            )
        if visit.get("admission_status") != "discharged" and not visit.get("discharge_date"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot create a discharge follow-up plan for a visit without a recorded discharge.",
            )
    else:
        visits = list_visits_for_patient(payload.patient_id, limit=50)
        has_discharged_visit = any(
            v.get("admission_status") == "discharged" or v.get("discharge_date")
            for v in visits
        )
        if not has_discharged_visit and not patient.get("discharge_date"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No recorded discharge exists for this patient.",
            )

    if get_discharge_plan_by_event(
        payload.patient_id, payload.discharge_date, payload.visit_id
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A discharge follow-up plan already exists for this discharge event.",
        )

    staff_name = _resolve_staff_name(payload.assigned_staff_id)

    try:
        created = insert_discharge_plan(
            {
                "patient_id": payload.patient_id,
                "patient_name": patient.get("patient_name"),
                "visit_id": payload.visit_id,
                "discharge_date": payload.discharge_date,
                "discharge_summary_ref": payload.discharge_summary_ref,
                "assigned_staff_id": payload.assigned_staff_id,
                "assigned_staff_name": staff_name,
                "followup_due_date": payload.followup_due_date,
                "status": "active",
                "required_activities": list(payload.required_activities),
                "notes": payload.notes,
                "created_by": actor_id,
            }
        )
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A discharge follow-up plan already exists for this discharge event.",
        ) from exc

    log_audit_event(
        event_type="discharge_plan_created",
        resource_type="discharge_followups",
        resource_id=created["plan_id"],
        status="success",
        metadata={
            "actor_id": actor_id,
            "patient_id": payload.patient_id,
            "activity_count": len(payload.required_activities),
        },
    )
    return _to_plan_response(created)


def get_discharge_plan(plan_id: str) -> DischargeFollowupResponse:
    doc = get_discharge_plan_by_id(plan_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Discharge follow-up plan not found.",
        )
    return _to_plan_response(doc)


def list_discharge_plans_service(
    patient_id: str | None = None,
    status_filter: str | None = None,
    assigned_staff_id: str | None = None,
    limit: int = 50,
    skip: int = 0,
) -> dict:
    total, docs = list_discharge_plans(
        patient_id=patient_id,
        status=status_filter,
        assigned_staff_id=assigned_staff_id,
        limit=limit,
        skip=skip,
    )
    return {
        "total": total,
        "limit": limit,
        "skip": skip,
        "items": [_to_plan_response(d) for d in docs],
    }


def update_discharge_plan_service(
    plan_id: str,
    payload: DischargeFollowupUpdate,
    actor_id: str,
) -> DischargeFollowupResponse:
    existing = get_discharge_plan_by_id(plan_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Discharge follow-up plan not found.",
        )

    updates = payload.model_dump(exclude_unset=True)
    if "assigned_staff_id" in updates:
        updates["assigned_staff_name"] = _resolve_staff_name(updates["assigned_staff_id"])

    updated = update_discharge_plan(plan_id, updates)
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found.")

    log_audit_event(
        event_type="discharge_plan_updated",
        resource_type="discharge_followups",
        resource_id=plan_id,
        status="success",
        metadata={"actor_id": actor_id, "updated_fields": sorted(updates.keys())},
    )
    return _to_plan_response(updated)


def create_followup_task(
    payload: CareFollowupTaskCreate,
    actor_id: str,
    idempotency_key: str | None = None,
) -> CareFollowupTaskResponse:
    plan = get_discharge_plan_by_id(payload.discharge_plan_id)
    if plan is None or plan.get("patient_id") != payload.patient_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Discharge follow-up plan not found for this patient.",
        )

    staff_name = _resolve_staff_name(payload.assigned_staff_id)
    effective_key = payload.idempotency_key or (
        idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None
    )

    doc, is_replay = insert_followup_task(
        {
            "patient_id": payload.patient_id,
            "patient_name": plan.get("patient_name"),
            "discharge_plan_id": payload.discharge_plan_id,
            "task_category": payload.task_category,
            "description": payload.description,
            "assigned_staff_id": payload.assigned_staff_id,
            "assigned_staff_name": staff_name,
            "due_date": payload.due_date,
            "completion_date": None,
            "completed_by": None,
            "status": "pending",
            "priority": payload.priority,
            "completion_notes": None,
            "created_by": actor_id,
        },
        idempotency_key=effective_key,
    )

    if not is_replay:
        log_audit_event(
            event_type="followup_task_created",
            resource_type="care_followup_tasks",
            resource_id=doc["task_id"],
            status="success",
            metadata={
                "actor_id": actor_id,
                "patient_id": payload.patient_id,
                "category": payload.task_category,
            },
        )
        if payload.assigned_staff_id:
            log_audit_event(
                event_type="followup_task_assigned",
                resource_type="care_followup_tasks",
                resource_id=doc["task_id"],
                status="success",
                metadata={
                    "actor_id": actor_id,
                    "assigned_staff_id": payload.assigned_staff_id,
                },
            )
            _, created_notif = create_notification_dedup(
                recipient_user_id=payload.assigned_staff_id,
                category="task_assigned",
                message=f"Follow-up task assigned ({payload.task_category.replace('_', ' ')}): due {payload.due_date}.",
                dedup_key=f"assigned:{doc['task_id']}:{payload.assigned_staff_id}",
                patient_id=payload.patient_id,
                related_task_id=doc["task_id"],
            )
            if created_notif:
                log_audit_event(
                    event_type="notification_generated",
                    resource_type="care_notifications",
                    resource_id=doc["task_id"],
                    status="success",
                    metadata={"category": "task_assigned"},
                )

    return _to_task_response(doc, idempotent_replay=is_replay)


def get_followup_task(task_id: str) -> CareFollowupTaskResponse:
    doc = get_followup_task_by_id(task_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Follow-up task not found.",
        )
    return _to_task_response(doc)


def list_followup_tasks_service(
    patient_id: str | None = None,
    discharge_plan_id: str | None = None,
    assigned_staff_id: str | None = None,
    status_filter: str | None = None,
    priority: str | None = None,
    limit: int = 100,
    skip: int = 0,
) -> dict:
    total, docs = list_followup_tasks(
        patient_id=patient_id,
        discharge_plan_id=discharge_plan_id,
        assigned_staff_id=assigned_staff_id,
        status=status_filter,
        priority=priority,
        limit=limit,
        skip=skip,
    )
    return {
        "total": total,
        "limit": limit,
        "skip": skip,
        "items": [_to_task_response(d) for d in docs],
    }


def update_followup_task_service(
    task_id: str,
    payload: CareFollowupTaskUpdate,
    actor_id: str,
) -> CareFollowupTaskResponse:
    existing = get_followup_task_by_id(task_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Follow-up task not found.",
        )

    updates = payload.model_dump(exclude_unset=True)
    if "assigned_staff_id" in updates:
        updates["assigned_staff_name"] = _resolve_staff_name(updates["assigned_staff_id"])
    if updates.get("status") == "completed":
        updates["completed_by"] = actor_id
        updates["completion_date"] = date.today().isoformat()

    updated = update_followup_task(task_id, updates)
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")

    if updates.get("assigned_staff_id") and updates["assigned_staff_id"] != existing.get("assigned_staff_id"):
        log_audit_event(
            event_type="followup_task_assigned",
            resource_type="care_followup_tasks",
            resource_id=task_id,
            status="success",
            metadata={
                "actor_id": actor_id,
                "assigned_staff_id": updates["assigned_staff_id"],
            },
        )
        create_notification_dedup(
            recipient_user_id=updates["assigned_staff_id"],
            category="task_assigned",
            message=f"Follow-up task assigned ({updated['task_category'].replace('_', ' ')}): due {updated['due_date']}.",
            dedup_key=f"assigned:{task_id}:{updates['assigned_staff_id']}",
            patient_id=updated["patient_id"],
            related_task_id=task_id,
        )

    if updates.get("status") == "completed":
        resolve_open_gaps_for_task(task_id, resolved_by=actor_id)

    return _to_task_response(updated)


def complete_followup_task(
    task_id: str,
    payload: CareFollowupTaskCompleteRequest,
    actor_id: str,
) -> CareFollowupTaskResponse:
    existing = get_followup_task_by_id(task_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Follow-up task not found.",
        )

    comp_date = payload.completion_date or date.today().isoformat()
    updated = update_followup_task(
        task_id,
        {
            "status": "completed",
            "completion_date": comp_date,
            "completed_by": actor_id,
            "completion_notes": payload.completion_notes,
        },
    )
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")

    resolved_gaps = resolve_open_gaps_for_task(
        task_id,
        resolved_by=actor_id,
        notes=payload.completion_notes or "Resolved upon authorized task completion.",
    )

    log_audit_event(
        event_type="followup_task_completed",
        resource_type="care_followup_tasks",
        resource_id=task_id,
        status="success",
        metadata={
            "actor_id": actor_id,
            "patient_id": updated["patient_id"],
            "resolved_gaps": len(resolved_gaps),
        },
    )

    recipient = updated.get("assigned_staff_id") or actor_id
    create_notification_dedup(
        recipient_user_id=recipient,
        category="task_completed",
        message=f"Follow-up task '{updated['description']}' completed on {comp_date}.",
        dedup_key=f"completed:{task_id}",
        patient_id=updated["patient_id"],
        related_task_id=task_id,
    )
    for g in resolved_gaps:
        log_audit_event(
            event_type="care_gap_resolved",
            resource_type="care_gaps",
            resource_id=g["gap_id"],
            status="success",
            metadata={"actor_id": actor_id, "task_id": task_id},
        )

    return _to_task_response(updated)
