from datetime import datetime, timezone

from bson import ObjectId
from fastapi import HTTPException, status

from app.core.database import database
from app.repositories.audit_repository import log_audit_event
from app.repositories.care_gap_repository import create_notification_dedup
from app.repositories.emergency_repository import (
    COLLECTION_NAME,
    ensure_emergency_indexes,
    get_emergency_case,
    insert_emergency_case,
    list_emergency_cases,
    update_emergency_case,
)
from app.repositories.patient_repository import get_patient_record
from app.schemas.auth import UserResponse
from app.schemas.emergency import (
    EmergencyAssessmentRequest,
    EmergencyAssignRequest,
    EmergencyCaseResponse,
    EmergencyDashboardResponse,
    EmergencyEscalateRequest,
    EmergencyRegisterRequest,
    EmergencyResolveRequest,
    EmergencyStatusUpdateRequest,
    StaffWorkloadItem,
)

ALLOWED_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "open": {"awaiting_clinical_assessment", "under_assessment", "escalated", "assigned", "in_progress"},
    "awaiting_clinical_assessment": {"under_assessment", "escalated", "assigned", "in_progress"},
    "under_assessment": {"escalated", "assigned", "in_progress", "resolved"},
    "escalated": {"under_assessment", "assigned", "in_progress", "resolved"},
    "assigned": {"under_assessment", "escalated", "in_progress", "resolved"},
    "in_progress": {"escalated", "assigned", "resolved"},
    "resolved": {"closed", "in_progress"},
    "closed": set(),
}

ACTIVE_EMERGENCY_STATUSES = {
    "open",
    "awaiting_clinical_assessment",
    "under_assessment",
    "escalated",
    "assigned",
    "in_progress",
}


def _notify_clinical_team(
    *,
    case_id: str,
    patient_id: str,
    category: str,
    message: str,
    roles: list[str],
    dedup_suffix: str,
) -> None:
    """Create non-PHI in-app notifications for authorized clinical staff."""
    try:
        staff_users = list(
            database["users"].find(
                {"role": {"$in": roles}, "is_active": True},
                {"_id": 1},
            )
        )
        for u in staff_users:
            create_notification_dedup(
                recipient_user_id=str(u["_id"]),
                category=category,
                message=message,
                dedup_key=f"{category}:{case_id}:{dedup_suffix}",
                patient_id=patient_id,
            )
    except Exception:
        pass


def register_emergency_case(
    payload: EmergencyRegisterRequest,
    actor: UserResponse,
    idempotency_key: str | None = None,
) -> EmergencyCaseResponse:
    """Register an emergency overflow case independently of the weekly Top-50 routine cap."""
    ensure_emergency_indexes()
    if payload.new_patient is not None:
        from app.services.patient_360_service import create_patient

        created_pt = create_patient(payload.new_patient, actor_id=actor.id, emergency_only=True)
        pid = created_pt.patient_id
        patient = created_pt.model_dump()
    else:
        pid = (payload.patient_id or "").strip()
        if not pid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide either an existing patient_id or new_patient details.",
            )
        patient = get_patient_record(pid)
        if patient is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Patient '{pid}' not found. Register the patient before creating an emergency case.",
            )

    effective_key = payload.idempotency_key or (
        idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None
    )
    now = datetime.now(timezone.utc)
    reported_at = payload.reported_at or now.isoformat()

    doc = {
        "patient_id": pid,
        "patient_name": patient.get("patient_name"),
        "reported_reason": payload.reported_reason,
        "reported_at": reported_at,
        "reported_by": actor.id,
        "reporter_name": payload.reporter_name or actor.name,
        "reporter_phone": payload.reporter_phone or patient.get("primary_phone"),
        "reporter_relation": payload.reporter_relation,
        "triage_status": "awaiting_clinical_assessment",
        "clinical_priority": None,
        "assessment_notes": None,
        "required_action": None,
        "assessed_by": None,
        "assessed_by_name": None,
        "assessed_at": None,
        "assigned_to": None,
        "assigned_to_name": None,
        "assigned_to_role": None,
        "assigned_department": None,
        "assigned_at": None,
        "status": "awaiting_clinical_assessment",
        "status_history": [
            {
                "previous_status": None,
                "new_status": "awaiting_clinical_assessment",
                "changed_by": actor.id,
                "changed_by_name": actor.name,
                "changed_at": now,
                "reason": "Emergency case registered (independent of weekly Top-50 routine cap)",
            }
        ],
        "escalation_history": [],
        "actions_taken": [
            {
                "action_type": "emergency_registered",
                "description": "Emergency case registered and queued for clinical assessment.",
                "actor_id": actor.id,
                "actor_name": actor.name,
                "actor_role": actor.role,
                "timestamp": now,
            }
        ],
        "resolution": None,
        "idempotency_key": effective_key,
    }

    created, replayed = insert_emergency_case(doc)
    if not replayed:
        try:
            database["competition_h3_prioritization"].delete_many({"$or": [{"patient_id": pid}, {"encounter_id": pid}]})
        except Exception:
            pass
        log_audit_event(
            event_type="emergency_case_registered",
            resource_type=COLLECTION_NAME,
            resource_id=created["case_id"],
            status="success",
            metadata={"actor_id": actor.id, "actor_role": actor.role, "patient_id": pid},
        )
        _notify_clinical_team(
            case_id=created["case_id"],
            patient_id=pid,
            category="emergency_registered",
            message=f"New emergency case {created['case_id']} awaiting clinical assessment.",
            roles=["admin", "clinician", "nurse", "care_team"],
            dedup_suffix="registered",
        )

    return EmergencyCaseResponse(**created, idempotent_replay=replayed)


def list_emergencies_service(
    *,
    patient_id: str | None = None,
    status_filter: str | None = None,
    priority: str | None = None,
    assigned_to: str | None = None,
    department: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    search: str | None = None,
    limit: int = 200,
) -> list[EmergencyCaseResponse]:
    docs = list_emergency_cases(
        patient_id=patient_id,
        status_filter=status_filter,
        priority=priority,
        assigned_to=assigned_to,
        department=department,
        date_from=date_from,
        date_to=date_to,
        search=search,
        limit=limit,
    )
    return [EmergencyCaseResponse(**d) for d in docs]


def get_emergency_detail_service(case_id: str, actor: UserResponse) -> EmergencyCaseResponse:
    doc = get_emergency_case(case_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Emergency case not found.")
    log_audit_event(
        event_type="emergency_case_viewed",
        resource_type=COLLECTION_NAME,
        resource_id=case_id,
        status="success",
        metadata={"actor_id": actor.id, "actor_role": actor.role, "patient_id": doc["patient_id"]},
    )
    return EmergencyCaseResponse(**doc)


def assess_emergency_case(
    case_id: str,
    payload: EmergencyAssessmentRequest,
    actor: UserResponse,
) -> EmergencyCaseResponse:
    """Record clinician/nurse triage assessment and trigger immediate escalation for critical cases."""
    existing = get_emergency_case(case_id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Emergency case not found.")
    if existing["status"] in {"resolved", "closed"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot assess a resolved or closed emergency case.",
        )

    now = datetime.now(timezone.utc)
    trigger_escalation = payload.clinical_priority == "critical" or payload.escalate_immediately
    new_status = "escalated" if trigger_escalation else ("assigned" if payload.assigned_to else "under_assessment")
    triage_status = "escalated" if trigger_escalation else "assessed"

    set_fields: dict = {
        "clinical_priority": payload.clinical_priority,
        "assessment_notes": payload.assessment_notes,
        "required_action": payload.required_action,
        "assessed_by": actor.id,
        "assessed_by_name": actor.name,
        "assessed_at": now,
        "triage_status": triage_status,
        "status": new_status,
    }
    if payload.assigned_department:
        set_fields["assigned_department"] = payload.assigned_department
    if payload.assigned_to:
        set_fields["assigned_to"] = payload.assigned_to
        set_fields["assigned_at"] = now

    push_fields: dict = {
        "status_history": {
            "previous_status": existing["status"],
            "new_status": new_status,
            "changed_by": actor.id,
            "changed_by_name": actor.name,
            "changed_at": now,
            "reason": f"Clinical assessment: {payload.clinical_priority} · {payload.required_action}",
        },
        "actions_taken": {
            "action_type": "clinical_assessment",
            "description": f"Assessed as {payload.clinical_priority}: {payload.assessment_notes[:160]}",
            "actor_id": actor.id,
            "actor_name": actor.name,
            "actor_role": actor.role,
            "timestamp": now,
        },
    }

    if trigger_escalation:
        push_fields["escalation_history"] = {
            "escalated_by": actor.id,
            "escalated_by_name": actor.name,
            "escalated_to_role": "clinician",
            "escalated_to_department": payload.assigned_department or "Emergency Medicine",
            "reason": f"Immediate escalation triggered ({payload.clinical_priority}): {payload.required_action}",
            "timestamp": now,
        }

    updated = update_emergency_case(case_id, set_fields, push_fields)
    assert updated is not None

    log_audit_event(
        event_type="emergency_case_assessed",
        resource_type=COLLECTION_NAME,
        resource_id=case_id,
        status="success",
        metadata={
            "actor_id": actor.id,
            "actor_role": actor.role,
            "clinical_priority": payload.clinical_priority,
            "escalated": trigger_escalation,
        },
    )

    if payload.clinical_priority in {"critical", "urgent"} or trigger_escalation:
        _notify_clinical_team(
            case_id=case_id,
            patient_id=existing["patient_id"],
            category="emergency_escalation" if trigger_escalation else "emergency_urgent",
            message=f"Emergency case {case_id} assessed as {payload.clinical_priority.upper()} — immediate attention required.",
            roles=["admin", "clinician", "nurse"],
            dedup_suffix=f"assessed:{payload.clinical_priority}",
        )

    return EmergencyCaseResponse(**updated)


def assign_emergency_case(
    case_id: str,
    payload: EmergencyAssignRequest,
    actor: UserResponse,
) -> EmergencyCaseResponse:
    existing = get_emergency_case(case_id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Emergency case not found.")
    if existing["status"] in {"resolved", "closed"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot assign a closed/resolved case.")

    staff_doc = None
    if payload.assigned_to:
        try:
            staff_doc = database["users"].find_one({"_id": ObjectId(payload.assigned_to), "is_active": True})
        except Exception:
            staff_doc = database["users"].find_one({"email_normalized": payload.assigned_to.lower(), "is_active": True})
        if staff_doc is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target clinical staff user not found.")

    now = datetime.now(timezone.utc)
    next_status = existing["status"] if existing["status"] in {"escalated", "in_progress"} else "assigned"
    staff_name = staff_doc.get("name") if staff_doc else None
    staff_role = staff_doc.get("role") if staff_doc else None
    staff_id = str(staff_doc["_id"]) if staff_doc else payload.assigned_to

    set_fields: dict = {
        "assigned_to": staff_id,
        "assigned_to_name": staff_name,
        "assigned_to_role": staff_role,
        "assigned_department": payload.assigned_department or existing.get("assigned_department"),
        "assigned_at": now,
        "status": next_status,
    }
    push_fields: dict = {
        "status_history": {
            "previous_status": existing["status"],
            "new_status": next_status,
            "changed_by": actor.id,
            "changed_by_name": actor.name,
            "changed_at": now,
            "reason": payload.notes or f"Assigned to {staff_name or payload.assigned_department or 'clinical team'}",
        },
        "actions_taken": {
            "action_type": "staff_assigned",
            "description": f"Assigned to {staff_name or 'Department'} ({payload.assigned_department or staff_role or 'Clinical'})",
            "actor_id": actor.id,
            "actor_name": actor.name,
            "actor_role": actor.role,
            "timestamp": now,
        },
    }
    updated = update_emergency_case(case_id, set_fields, push_fields)
    assert updated is not None

    log_audit_event(
        event_type="emergency_case_assigned",
        resource_type=COLLECTION_NAME,
        resource_id=case_id,
        status="success",
        metadata={"actor_id": actor.id, "assigned_to": staff_id, "department": set_fields["assigned_department"]},
    )
    if staff_id:
        create_notification_dedup(
            recipient_user_id=staff_id,
            category="emergency_assigned",
            message=f"You have been assigned emergency case {case_id}.",
            dedup_key=f"emergency_assigned:{case_id}:{staff_id}",
            patient_id=existing["patient_id"],
        )

    return EmergencyCaseResponse(**updated)


def update_emergency_status(
    case_id: str,
    payload: EmergencyStatusUpdateRequest,
    actor: UserResponse,
) -> EmergencyCaseResponse:
    existing = get_emergency_case(case_id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Emergency case not found.")

    cur_status = existing["status"]
    if payload.status == cur_status:
        return EmergencyCaseResponse(**existing)

    allowed = ALLOWED_STATUS_TRANSITIONS.get(cur_status, set())
    if payload.status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Transition from '{cur_status}' to '{payload.status}' is not permitted.",
        )

    if payload.status in {"resolved", "closed"} and not existing.get("resolution"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Emergency case cannot be marked resolved or closed without a recorded resolution.",
        )

    now = datetime.now(timezone.utc)
    updated = update_emergency_case(
        case_id,
        {"status": payload.status},
        {
            "status_history": {
                "previous_status": cur_status,
                "new_status": payload.status,
                "changed_by": actor.id,
                "changed_by_name": actor.name,
                "changed_at": now,
                "reason": payload.reason or f"Status updated to {payload.status}",
            },
            "actions_taken": {
                "action_type": "status_changed",
                "description": f"Status changed from {cur_status} to {payload.status}",
                "actor_id": actor.id,
                "actor_name": actor.name,
                "actor_role": actor.role,
                "timestamp": now,
            },
        },
    )
    assert updated is not None
    log_audit_event(
        event_type="emergency_status_updated",
        resource_type=COLLECTION_NAME,
        resource_id=case_id,
        status="success",
        metadata={"actor_id": actor.id, "from": cur_status, "to": payload.status},
    )
    return EmergencyCaseResponse(**updated)


def escalate_emergency_case(
    case_id: str,
    payload: EmergencyEscalateRequest,
    actor: UserResponse,
) -> EmergencyCaseResponse:
    existing = get_emergency_case(case_id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Emergency case not found.")
    if existing["status"] in {"resolved", "closed"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot escalate a resolved/closed case.")

    now = datetime.now(timezone.utc)
    updated = update_emergency_case(
        case_id,
        {
            "status": "escalated",
            "triage_status": "escalated",
            "assigned_department": payload.escalated_to_department or existing.get("assigned_department"),
        },
        {
            "status_history": {
                "previous_status": existing["status"],
                "new_status": "escalated",
                "changed_by": actor.id,
                "changed_by_name": actor.name,
                "changed_at": now,
                "reason": payload.reason,
            },
            "escalation_history": {
                "escalated_by": actor.id,
                "escalated_by_name": actor.name,
                "escalated_to_role": payload.escalated_to_role,
                "escalated_to_department": payload.escalated_to_department,
                "reason": payload.reason,
                "timestamp": now,
            },
            "actions_taken": {
                "action_type": "escalated",
                "description": f"Escalated to {payload.escalated_to_department or payload.escalated_to_role}: {payload.reason}",
                "actor_id": actor.id,
                "actor_name": actor.name,
                "actor_role": actor.role,
                "timestamp": now,
            },
        },
    )
    assert updated is not None
    log_audit_event(
        event_type="emergency_case_escalated",
        resource_type=COLLECTION_NAME,
        resource_id=case_id,
        status="success",
        metadata={"actor_id": actor.id, "department": payload.escalated_to_department},
    )
    _notify_clinical_team(
        case_id=case_id,
        patient_id=existing["patient_id"],
        category="emergency_escalation",
        message=f"ESCALATION: Emergency case {case_id} escalated to {payload.escalated_to_department or 'Clinical Team'}.",
        roles=["admin", "clinician"],
        dedup_suffix=f"esc:{int(now.timestamp())}",
    )
    return EmergencyCaseResponse(**updated)


def resolve_emergency_case(
    case_id: str,
    payload: EmergencyResolveRequest,
    actor: UserResponse,
) -> EmergencyCaseResponse:
    existing = get_emergency_case(case_id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Emergency case not found.")

    now = datetime.now(timezone.utc)
    resolution_doc = {
        "summary": payload.summary,
        "outcome": payload.outcome,
        "resolved_by": actor.id,
        "resolved_by_name": actor.name,
        "resolved_at": now,
    }
    updated = update_emergency_case(
        case_id,
        {"status": "resolved", "resolution": resolution_doc},
        {
            "status_history": {
                "previous_status": existing["status"],
                "new_status": "resolved",
                "changed_by": actor.id,
                "changed_by_name": actor.name,
                "changed_at": now,
                "reason": f"Resolved ({payload.outcome}): {payload.summary[:140]}",
            },
            "actions_taken": {
                "action_type": "resolved",
                "description": f"Case resolved ({payload.outcome}): {payload.summary}",
                "actor_id": actor.id,
                "actor_name": actor.name,
                "actor_role": actor.role,
                "timestamp": now,
            },
        },
    )
    assert updated is not None
    log_audit_event(
        event_type="emergency_case_resolved",
        resource_type=COLLECTION_NAME,
        resource_id=case_id,
        status="success",
        metadata={"actor_id": actor.id, "outcome": payload.outcome},
    )
    return EmergencyCaseResponse(**updated)


def get_emergency_dashboard_service() -> EmergencyDashboardResponse:
    all_cases = list_emergency_cases(limit=1000)
    weekly_selected = 0
    try:
        from app.services.prioritization_service import build_call_list

        weekly_selected = min(len(build_call_list().items), 50)
    except Exception:
        weekly_selected = 0

    return EmergencyDashboardResponse(
        total_emergency_cases=len(all_cases),
        awaiting_clinical_assessment=sum(1 for c in all_cases if c.get("status") == "awaiting_clinical_assessment"),
        critical_cases=sum(1 for c in all_cases if c.get("clinical_priority") == "critical" and c.get("status") not in {"resolved", "closed"}),
        urgent_cases=sum(1 for c in all_cases if c.get("clinical_priority") == "urgent" and c.get("status") not in {"resolved", "closed"}),
        in_progress_cases=sum(1 for c in all_cases if c.get("status") in {"under_assessment", "escalated", "assigned", "in_progress"}),
        resolved_cases=sum(1 for c in all_cases if c.get("status") in {"resolved", "closed"}),
        weekly_routine_selected=weekly_selected,
        weekly_routine_capacity=50,
        weekly_routine_full=weekly_selected >= 50,
        emergency_queue_active=sum(1 for c in all_cases if c.get("status") in ACTIVE_EMERGENCY_STATUSES),
    )


def get_staff_workload_service() -> list[StaffWorkloadItem]:
    staff_docs = list(
        database["users"].find(
            {"role": {"$in": ["clinician", "nurse", "care_team", "admin"]}, "is_active": True},
            {"name": 1, "role": 1, "email_normalized": 1},
        )
    )
    active_cases = list(
        database[COLLECTION_NAME].find(
            {"status": {"$in": list(ACTIVE_EMERGENCY_STATUSES)}, "assigned_to": {"$ne": None}},
            {"assigned_to": 1},
        )
    )
    counts: dict[str, int] = {}
    for c in active_cases:
        sid = str(c.get("assigned_to") or "")
        if sid:
            counts[sid] = counts.get(sid, 0) + 1

    items = [
        StaffWorkloadItem(
            staff_id=str(s["_id"]),
            name=str(s.get("name") or s.get("email_normalized") or "Staff"),
            role=str(s.get("role") or "clinician"),
            email=str(s.get("email_normalized") or ""),
            active_emergency_cases=counts.get(str(s["_id"]), 0),
        )
        for s in staff_docs
    ]
    items.sort(key=lambda x: (x.active_emergency_cases, x.name))
    return items


def maybe_flag_critical_readmission_emergency(
    *,
    patient_id: str,
    probability: float,
    actor_id: str,
) -> None:
    """When a patient's predicted readmission risk is critical (>= 80%, e.g. 96%), queue for clinician triage review."""
    if probability < 0.80:
        return
    try:
        ensure_emergency_indexes()
        existing_active = database[COLLECTION_NAME].find_one(
            {"patient_id": patient_id, "status": {"$in": list(ACTIVE_EMERGENCY_STATUSES)}},
            {"_id": 1},
        )
        if existing_active is not None:
            return
        patient = get_patient_record(patient_id)
        if patient is None:
            return
        now = datetime.now(timezone.utc)
        pct = round(probability * 100)
        doc = {
            "patient_id": patient_id,
            "patient_name": patient.get("patient_name"),
            "reported_reason": f"Critical readmission risk estimate ({pct}%) — flagged for clinician triage assessment",
            "reported_at": now.isoformat(),
            "reported_by": actor_id,
            "reporter_name": "ReadmitAI Risk Triage Flag",
            "reporter_phone": patient.get("primary_phone"),
            "reporter_relation": "automated_risk_flag",
            "triage_status": "awaiting_clinical_assessment",
            "clinical_priority": None,
            "assessment_notes": None,
            "required_action": None,
            "assessed_by": None,
            "assessed_by_name": None,
            "assessed_at": None,
            "assigned_to": None,
            "assigned_to_name": None,
            "assigned_to_role": None,
            "assigned_department": None,
            "assigned_at": None,
            "status": "awaiting_clinical_assessment",
            "status_history": [
                {
                    "previous_status": None,
                    "new_status": "awaiting_clinical_assessment",
                    "changed_by": actor_id,
                    "changed_by_name": "System Risk Flag",
                    "changed_at": now,
                    "reason": f"Critical predicted readmission risk ({pct}%) queued for clinician assessment",
                }
            ],
            "escalation_history": [],
            "actions_taken": [
                {
                    "action_type": "risk_triage_flagged",
                    "description": f"Flagged for clinician emergency triage review ({pct}% model risk estimate).",
                    "actor_id": actor_id,
                    "actor_name": "System Risk Flag",
                    "actor_role": "system",
                    "timestamp": now,
                }
            ],
            "resolution": None,
            "idempotency_key": f"auto-critical:{patient_id}:{now.date().isoformat()}",
        }
        created, replayed = insert_emergency_case(doc)
        if not replayed:
            try:
                database["competition_h3_prioritization"].delete_many({"$or": [{"patient_id": patient_id}, {"encounter_id": patient_id}]})
            except Exception:
                pass
            log_audit_event(
                event_type="emergency_case_auto_flagged",
                resource_type=COLLECTION_NAME,
                resource_id=created["case_id"],
                status="success",
                metadata={"actor_id": actor_id, "patient_id": patient_id, "probability": probability},
            )
            _notify_clinical_team(
                case_id=created["case_id"],
                patient_id=patient_id,
                category="emergency_registered",
                message=f"Critical risk ({pct}%) flagged for {patient.get('patient_name') or patient_id} ({created['case_id']}).",
                roles=["admin", "clinician", "nurse", "care_team"],
                dedup_suffix="auto-flag",
            )
    except Exception:
        pass
