from fastapi import APIRouter, Depends, Header, Query, status

from app.api.deps import require_roles
from app.schemas.auth import UserResponse
from app.schemas.discharge_followup import (
    CareFollowupTaskCompleteRequest,
    CareFollowupTaskCreate,
    CareFollowupTaskResponse,
    CareFollowupTaskUpdate,
    DischargeFollowupCreate,
    DischargeFollowupResponse,
    DischargeFollowupUpdate,
)
from app.services.discharge_followup_service import (
    complete_followup_task,
    create_discharge_plan,
    create_followup_task,
    get_discharge_plan,
    get_followup_task,
    list_discharge_plans_service,
    list_followup_tasks_service,
    update_discharge_plan_service,
    update_followup_task_service,
)

router = APIRouter(tags=["CareGap AI — Discharge Follow-ups & Tasks"])


@router.post(
    "/discharge-followups",
    response_model=DischargeFollowupResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_discharge_followup_endpoint(
    payload: DischargeFollowupCreate,
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> DischargeFollowupResponse:
    return create_discharge_plan(payload, actor_id=current_user.id)


@router.get("/discharge-followups")
def list_discharge_followups_endpoint(
    patient_id: str | None = Query(default=None, max_length=64),
    status_filter: str | None = Query(
        default=None,
        alias="status",
        pattern="^(active|completed|overdue|cancelled)$",
    ),
    assigned_staff_id: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
    skip: int = Query(default=0, ge=0),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> dict:
    return list_discharge_plans_service(
        patient_id=patient_id,
        status_filter=status_filter,
        assigned_staff_id=assigned_staff_id,
        limit=limit,
        skip=skip,
    )


@router.get("/discharge-followups/{plan_id}", response_model=DischargeFollowupResponse)
def get_discharge_followup_endpoint(
    plan_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> DischargeFollowupResponse:
    return get_discharge_plan(plan_id)


@router.patch("/discharge-followups/{plan_id}", response_model=DischargeFollowupResponse)
def update_discharge_followup_endpoint(
    plan_id: str,
    payload: DischargeFollowupUpdate,
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> DischargeFollowupResponse:
    return update_discharge_plan_service(plan_id, payload, actor_id=current_user.id)


@router.post(
    "/care-followup-tasks",
    response_model=CareFollowupTaskResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_care_followup_task_endpoint(
    payload: CareFollowupTaskCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> CareFollowupTaskResponse:
    return create_followup_task(
        payload,
        actor_id=current_user.id,
        idempotency_key=idempotency_key,
    )


@router.get("/care-followup-tasks")
def list_care_followup_tasks_endpoint(
    patient_id: str | None = Query(default=None, max_length=64),
    discharge_plan_id: str | None = Query(default=None, max_length=64),
    assigned_staff_id: str | None = Query(default=None, max_length=64),
    status_filter: str | None = Query(
        default=None,
        alias="status",
        pattern="^(pending|in_progress|completed|overdue|cancelled)$",
    ),
    priority: str | None = Query(default=None, pattern="^(high|medium|low)$"),
    limit: int = Query(default=100, ge=1, le=200),
    skip: int = Query(default=0, ge=0),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> dict:
    return list_followup_tasks_service(
        patient_id=patient_id,
        discharge_plan_id=discharge_plan_id,
        assigned_staff_id=assigned_staff_id,
        status_filter=status_filter,
        priority=priority,
        limit=limit,
        skip=skip,
    )


@router.get("/care-followup-tasks/{task_id}", response_model=CareFollowupTaskResponse)
def get_care_followup_task_endpoint(
    task_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> CareFollowupTaskResponse:
    return get_followup_task(task_id)


@router.patch("/care-followup-tasks/{task_id}", response_model=CareFollowupTaskResponse)
def update_care_followup_task_endpoint(
    task_id: str,
    payload: CareFollowupTaskUpdate,
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> CareFollowupTaskResponse:
    return update_followup_task_service(task_id, payload, actor_id=current_user.id)


@router.post(
    "/care-followup-tasks/{task_id}/complete",
    response_model=CareFollowupTaskResponse,
)
def complete_care_followup_task_endpoint(
    task_id: str,
    payload: CareFollowupTaskCompleteRequest = CareFollowupTaskCompleteRequest(),
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> CareFollowupTaskResponse:
    return complete_followup_task(task_id, payload, actor_id=current_user.id)
