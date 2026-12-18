from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import require_roles
from app.repositories.care_gap_repository import (
    get_care_gap_by_id,
    list_care_gaps,
    list_notifications_for_user,
    mark_all_notifications_read,
    mark_notification_read,
)
from app.schemas.auth import UserResponse
from app.schemas.care_gap import (
    CareGapDetectResponse,
    CareGapOverviewResponse,
    CareGapResolveRequest,
    CareGapResponse,
    CareNotificationResponse,
    PatientCareGapSummaryResponse,
)
from app.services.care_gap_service import (
    get_care_gap_overview,
    get_care_gap_trends,
    get_overdue_followups,
    get_patient_care_gap_summary,
    resolve_care_gap,
    run_care_gap_detection,
)

router = APIRouter(tags=["CareGap AI — Detection, Analytics & Notifications"])


@router.get("/care-gaps")
def list_care_gaps_endpoint(
    patient_id: str | None = Query(default=None, max_length=64),
    status_filter: str | None = Query(
        default=None, alias="status", pattern="^(open|resolved)$"
    ),
    severity: str | None = Query(default=None, pattern="^(high|medium|low)$"),
    gap_category: str | None = Query(default=None, max_length=64),
    assigned_staff_id: str | None = Query(default=None, max_length=64),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    skip: int = Query(default=0, ge=0),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> dict:
    total, docs = list_care_gaps(
        patient_id=patient_id,
        status=status_filter,
        severity=severity,
        gap_category=gap_category,
        assigned_staff_id=assigned_staff_id,
        start_date=start_date.isoformat() if start_date else None,
        end_date=end_date.isoformat() if end_date else None,
        limit=limit,
        skip=skip,
    )
    return {
        "total": total,
        "limit": limit,
        "skip": skip,
        "items": [CareGapResponse(**d) for d in docs],
    }


@router.get("/care-gaps/{gap_id}", response_model=CareGapResponse)
def get_care_gap_endpoint(
    gap_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> CareGapResponse:
    doc = get_care_gap_by_id(gap_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Care gap not found.",
        )
    return CareGapResponse(**doc)


@router.get("/patients/{patient_id}/care-gaps", response_model=PatientCareGapSummaryResponse)
def get_patient_care_gaps_endpoint(
    patient_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> PatientCareGapSummaryResponse:
    return get_patient_care_gap_summary(patient_id)


@router.post("/care-gaps/detect", response_model=CareGapDetectResponse)
def detect_care_gaps_endpoint(
    patient_id: str | None = Query(default=None, max_length=64),
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> CareGapDetectResponse:
    return run_care_gap_detection(actor_id=current_user.id, patient_id=patient_id)


@router.post("/care-gaps/{gap_id}/resolve", response_model=CareGapResponse)
def resolve_care_gap_endpoint(
    gap_id: str,
    payload: CareGapResolveRequest = CareGapResolveRequest(),
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> CareGapResponse:
    return resolve_care_gap(gap_id, payload, actor_id=current_user.id)


@router.get("/analytics/care-gap-overview", response_model=CareGapOverviewResponse)
def get_care_gap_overview_endpoint(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    patient_id: str | None = Query(default=None, max_length=64),
    assigned_staff_id: str | None = Query(default=None, max_length=64),
    priority: str | None = Query(default=None, pattern="^(high|medium|low)$"),
    task_status: str | None = Query(
        default=None,
        pattern="^(pending|in_progress|completed|overdue|cancelled)$",
    ),
    category: str | None = Query(default=None, max_length=64),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> CareGapOverviewResponse:
    return get_care_gap_overview(
        start_date=start_date.isoformat() if start_date else None,
        end_date=end_date.isoformat() if end_date else None,
        patient_id=patient_id,
        assigned_staff_id=assigned_staff_id,
        priority=priority,
        task_status=task_status,
        category=category,
    )


@router.get("/analytics/overdue-followups")
def get_overdue_followups_endpoint(
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> dict:
    return get_overdue_followups()


@router.get("/analytics/care-gap-trends")
def get_care_gap_trends_endpoint(
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> dict:
    return get_care_gap_trends()


@router.get("/notifications", response_model=list[CareNotificationResponse])
def list_my_notifications_endpoint(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: UserResponse = Depends(
        require_roles("admin", "clinician", "care_team", "nurse", "pharmacist")
    ),
) -> list[CareNotificationResponse]:
    docs = list_notifications_for_user(
        recipient_user_id=current_user.id,
        unread_only=unread_only,
        limit=limit,
    )
    return [CareNotificationResponse(**d) for d in docs]


@router.post("/notifications/{notification_id}/read", response_model=CareNotificationResponse)
def mark_notification_read_endpoint(
    notification_id: str,
    current_user: UserResponse = Depends(
        require_roles("admin", "clinician", "care_team", "nurse", "pharmacist")
    ),
) -> CareNotificationResponse:
    updated = mark_notification_read(notification_id, recipient_user_id=current_user.id)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found.",
        )
    return CareNotificationResponse(**updated)


@router.post("/notifications/read-all")
def mark_all_notifications_read_endpoint(
    current_user: UserResponse = Depends(
        require_roles("admin", "clinician", "care_team", "nurse", "pharmacist")
    ),
) -> dict:
    updated = mark_all_notifications_read(recipient_user_id=current_user.id)
    return {"marked_read": updated}
