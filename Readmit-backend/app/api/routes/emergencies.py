from fastapi import APIRouter, Depends, Header, Query, status

from app.api.deps import require_roles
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
from app.services.emergency_service import (
    assess_emergency_case,
    assign_emergency_case,
    escalate_emergency_case,
    get_emergency_dashboard_service,
    get_emergency_detail_service,
    get_staff_workload_service,
    list_emergencies_service,
    register_emergency_case,
    resolve_emergency_case,
    update_emergency_status,
)

router = APIRouter(prefix="/v1/emergencies", tags=["Emergency Overflow Queue"])


@router.post("", response_model=EmergencyCaseResponse, status_code=status.HTTP_201_CREATED)
def register_emergency_endpoint(
    payload: EmergencyRegisterRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "nurse", "care_team")),
) -> EmergencyCaseResponse:
    return register_emergency_case(payload, actor=current_user, idempotency_key=idempotency_key)


@router.get("", response_model=list[EmergencyCaseResponse])
def list_emergencies_endpoint(
    patient_id: str | None = Query(default=None, max_length=64),
    status_filter: str | None = Query(default=None, alias="status", max_length=40),
    priority: str | None = Query(default=None, max_length=32),
    assigned_to: str | None = Query(default=None, max_length=64),
    department: str | None = Query(default=None, max_length=100),
    date_from: str | None = Query(default=None, max_length=20),
    date_to: str | None = Query(default=None, max_length=20),
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=200, ge=1, le=500),
    _: UserResponse = Depends(require_roles("admin", "clinician", "nurse", "care_team")),
) -> list[EmergencyCaseResponse]:
    return list_emergencies_service(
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


@router.get("/dashboard", response_model=EmergencyDashboardResponse)
def get_emergency_dashboard_endpoint(
    _: UserResponse = Depends(require_roles("admin", "clinician", "nurse", "care_team")),
) -> EmergencyDashboardResponse:
    return get_emergency_dashboard_service()


@router.get("/staff-workload", response_model=list[StaffWorkloadItem])
def get_staff_workload_endpoint(
    _: UserResponse = Depends(require_roles("admin", "clinician")),
) -> list[StaffWorkloadItem]:
    return get_staff_workload_service()


@router.get("/{case_id}", response_model=EmergencyCaseResponse)
def get_emergency_detail_endpoint(
    case_id: str,
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "nurse", "care_team")),
) -> EmergencyCaseResponse:
    return get_emergency_detail_service(case_id, actor=current_user)


@router.patch("/{case_id}/assessment", response_model=EmergencyCaseResponse)
def assess_emergency_endpoint(
    case_id: str,
    payload: EmergencyAssessmentRequest,
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "nurse")),
) -> EmergencyCaseResponse:
    return assess_emergency_case(case_id, payload, actor=current_user)


@router.patch("/{case_id}/assign", response_model=EmergencyCaseResponse)
def assign_emergency_endpoint(
    case_id: str,
    payload: EmergencyAssignRequest,
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> EmergencyCaseResponse:
    return assign_emergency_case(case_id, payload, actor=current_user)


@router.patch("/{case_id}/status", response_model=EmergencyCaseResponse)
def update_emergency_status_endpoint(
    case_id: str,
    payload: EmergencyStatusUpdateRequest,
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "nurse", "care_team")),
) -> EmergencyCaseResponse:
    return update_emergency_status(case_id, payload, actor=current_user)


@router.post("/{case_id}/escalate", response_model=EmergencyCaseResponse)
def escalate_emergency_endpoint(
    case_id: str,
    payload: EmergencyEscalateRequest,
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "nurse")),
) -> EmergencyCaseResponse:
    return escalate_emergency_case(case_id, payload, actor=current_user)


@router.post("/{case_id}/resolve", response_model=EmergencyCaseResponse)
def resolve_emergency_endpoint(
    case_id: str,
    payload: EmergencyResolveRequest,
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "nurse")),
) -> EmergencyCaseResponse:
    return resolve_emergency_case(case_id, payload, actor=current_user)
