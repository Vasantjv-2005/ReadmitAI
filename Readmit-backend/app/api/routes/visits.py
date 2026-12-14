from fastapi import APIRouter, Depends, Query

from app.api.deps import require_roles
from app.schemas.auth import UserResponse
from app.schemas.visit import (
    PatientVisitResponse,
    RecentVisitsResponse,
    VisitDashboardSummaryResponse,
)
from app.services.visit_service import (
    get_individual_visit,
    get_recent_visits,
    get_visit_dashboard_summary,
)

router = APIRouter(prefix="/visits", tags=["Hospital Visits & Readmission Tracking"])


@router.get("/summary", response_model=VisitDashboardSummaryResponse)
def get_visits_summary_endpoint(
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> VisitDashboardSummaryResponse:
    return get_visit_dashboard_summary()


@router.get("/recent", response_model=RecentVisitsResponse)
def get_recent_visits_endpoint(
    limit: int = Query(default=50, ge=1, le=200),
    skip: int = Query(default=0, ge=0),
    patient_id: str | None = Query(default=None, max_length=64),
    admission_status: str | None = Query(
        default=None,
        pattern="^(normal_visit|follow_up|emergency|admitted|discharged|outpatient|observation|telehealth)$",
    ),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> RecentVisitsResponse:
    return get_recent_visits(
        limit=limit,
        skip=skip,
        patient_id=patient_id,
        admission_status=admission_status,
    )


@router.get("/{visit_id}", response_model=PatientVisitResponse)
def get_visit_by_id_endpoint(
    visit_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> PatientVisitResponse:
    return get_individual_visit(visit_id)
