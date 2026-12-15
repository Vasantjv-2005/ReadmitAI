from datetime import date

from fastapi import APIRouter, Depends, Query

from app.api.deps import require_roles
from app.schemas.auth import UserResponse
from app.schemas.repeat_visit_intelligence import (
    ConditionPatternReport,
    InterventionGapReport,
    JourneyEvent,
    PredictionHistoryReport,
    RepeatVisitAnalyticsOverviewResponse,
    RepeatVisitIntelligenceResponse,
    VisitReadmissionDetail,
)
from app.services.repeat_visit_intelligence_service import (
    get_patient_repeat_visit_intelligence,
    get_repeat_visit_analytics_overview,
)

router = APIRouter(tags=["Repeat-Visit Pattern Intelligence"])


@router.get(
    "/patients/{patient_id}/repeat-visit-intelligence",
    response_model=RepeatVisitIntelligenceResponse,
)
def get_patient_repeat_visit_intelligence_endpoint(
    patient_id: str,
    readmission_window_days: int = Query(default=30, ge=1, le=90),
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> RepeatVisitIntelligenceResponse:
    return get_patient_repeat_visit_intelligence(
        patient_id=patient_id,
        actor_id=current_user.id,
        readmission_window_days=readmission_window_days,
        log_audit=True,
    )


@router.get(
    "/patients/{patient_id}/visit-patterns",
    response_model=list[VisitReadmissionDetail],
)
def get_patient_visit_patterns_endpoint(
    patient_id: str,
    readmission_window_days: int = Query(default=30, ge=1, le=90),
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> list[VisitReadmissionDetail]:
    report = get_patient_repeat_visit_intelligence(
        patient_id=patient_id,
        actor_id=current_user.id,
        readmission_window_days=readmission_window_days,
        log_audit=False,
    )
    return report.visit_classifications


@router.get(
    "/patients/{patient_id}/condition-patterns",
    response_model=ConditionPatternReport,
)
def get_patient_condition_patterns_endpoint(
    patient_id: str,
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> ConditionPatternReport:
    report = get_patient_repeat_visit_intelligence(
        patient_id=patient_id,
        actor_id=current_user.id,
        log_audit=False,
    )
    return report.condition_patterns


@router.get(
    "/patients/{patient_id}/intervention-gaps",
    response_model=InterventionGapReport,
)
def get_patient_intervention_gaps_endpoint(
    patient_id: str,
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> InterventionGapReport:
    report = get_patient_repeat_visit_intelligence(
        patient_id=patient_id,
        actor_id=current_user.id,
        log_audit=False,
    )
    return report.intervention_gaps


@router.get(
    "/patients/{patient_id}/prediction-history",
    response_model=PredictionHistoryReport,
)
def get_patient_prediction_history_endpoint(
    patient_id: str,
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> PredictionHistoryReport:
    report = get_patient_repeat_visit_intelligence(
        patient_id=patient_id,
        actor_id=current_user.id,
        log_audit=False,
    )
    return report.prediction_history


@router.get(
    "/patients/{patient_id}/journey-timeline",
    response_model=list[JourneyEvent],
)
def get_patient_journey_timeline_endpoint(
    patient_id: str,
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> list[JourneyEvent]:
    report = get_patient_repeat_visit_intelligence(
        patient_id=patient_id,
        actor_id=current_user.id,
        log_audit=False,
    )
    return report.journey_timeline


@router.get(
    "/analytics/repeat-visit-overview",
    response_model=RepeatVisitAnalyticsOverviewResponse,
)
def get_repeat_visit_analytics_overview_endpoint(
    search: str | None = Query(default=None, max_length=100),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    condition: str | None = Query(default=None, max_length=100),
    min_visits: int = Query(default=1, ge=1, le=50),
    readmission_window_days: int = Query(default=30, ge=1, le=90),
    intervention_status: str | None = Query(
        default=None,
        pattern="^(pending|in_progress|completed|unreachable|cancelled)$",
    ),
    limit: int = Query(default=50, ge=1, le=200),
    skip: int = Query(default=0, ge=0),
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> RepeatVisitAnalyticsOverviewResponse:
    return get_repeat_visit_analytics_overview(
        actor_id=current_user.id,
        search=search,
        start_date=start_date.isoformat() if start_date else None,
        end_date=end_date.isoformat() if end_date else None,
        condition=condition,
        min_visits=min_visits,
        readmission_window_days=readmission_window_days,
        intervention_status=intervention_status,
        limit=limit,
        skip=skip,
    )
