"""FastAPI routes for Zenith '26 H3 Competition."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse

from app.api.deps import require_roles
from app.schemas.auth import UserResponse
from app.schemas.competition_h3 import (
    H3InterventionCreateRequest,
    H3InterventionUpdateRequest,
    H3PrioritizationUpdateRequest,
    H3SyncResponse,
    H3WeeklyReportResponse,
)
from app.services.competition_h3_service import (
    create_h3_intervention_service,
    export_h3_weekly_report_csv,
    get_h3_dataset_audit_service,
    get_h3_encounter_explanation_service,
    get_h3_fairness_service,
    get_h3_models_metrics_service,
    get_h3_predictions_service,
    get_h3_weekly_prioritization_service,
    get_h3_weekly_report_service,
    list_h3_interventions_service,
    sync_h3_competition_data,
    update_h3_intervention_service,
    update_h3_prioritization_service,
    validate_h3_submission_service,
)

router = APIRouter(prefix="/v1/competition/h3", tags=["Zenith H3 Competition"])


@router.post("/sync", response_model=H3SyncResponse)
def sync_h3_endpoint(
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> H3SyncResponse:
    return sync_h3_competition_data(actor_id=current_user.id)


@router.get("/dataset/audit")
def h3_dataset_audit_endpoint(
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> dict:
    return get_h3_dataset_audit_service()


@router.get("/models/metrics")
def h3_models_metrics_endpoint(
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> dict:
    return get_h3_models_metrics_service()


@router.get("/fairness/summary")
def h3_fairness_summary_endpoint(
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> dict:
    return get_h3_fairness_service()


@router.get("/predictions")
def h3_predictions_endpoint(
    split: str = Query(default="test", max_length=20),
    week_start: str | None = Query(default=None, max_length=20),
    q: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
    skip: int = Query(default=0, ge=0),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> dict:
    return get_h3_predictions_service(split=split, week_start=week_start, q=q, limit=limit, skip=skip)


@router.get("/predictions/{encounter_id}/explanation")
def h3_encounter_explanation_endpoint(
    encounter_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> dict:
    return get_h3_encounter_explanation_service(encounter_id)


@router.get("/prioritization/weekly")
def h3_weekly_prioritization_endpoint(
    week_start: str | None = Query(default=None, max_length=20),
    assigned_staff: str | None = Query(default=None, max_length=40),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> dict:
    return get_h3_weekly_prioritization_service(week_start=week_start, assigned_staff=assigned_staff)


@router.patch("/prioritization/{week_start}/{encounter_id}")
def h3_update_prioritization_endpoint(
    week_start: str,
    encounter_id: str,
    payload: H3PrioritizationUpdateRequest,
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> dict:
    return update_h3_prioritization_service(week_start, encounter_id, payload, actor_id=current_user.id)


@router.get("/interventions")
def h3_list_interventions_endpoint(
    week_start: str | None = Query(default=None, max_length=20),
    encounter_id: str | None = Query(default=None, max_length=64),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> list[dict]:
    return list_h3_interventions_service(week_start=week_start, encounter_id=encounter_id)


@router.post("/interventions", status_code=201)
def h3_create_intervention_endpoint(
    payload: H3InterventionCreateRequest,
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> dict:
    return create_h3_intervention_service(payload, actor_id=current_user.id)


@router.patch("/interventions/{intervention_id}")
def h3_update_intervention_endpoint(
    intervention_id: str,
    payload: H3InterventionUpdateRequest,
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> dict:
    return update_h3_intervention_service(intervention_id, payload, actor_id=current_user.id)


@router.get("/reports/weekly", response_model=H3WeeklyReportResponse)
def h3_weekly_report_endpoint(
    week_start: str | None = Query(default=None, max_length=20),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> H3WeeklyReportResponse:
    return get_h3_weekly_report_service(week_start=week_start)


@router.get("/reports/weekly/export")
def h3_export_weekly_report_endpoint(
    week_start: str | None = Query(default=None, max_length=20),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> PlainTextResponse:
    wk, csv_text = export_h3_weekly_report_csv(week_start=week_start)
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="h3_monday_report_{wk}.csv"'},
    )


@router.get("/submission/validate")
def h3_validate_submission_endpoint(
    _: UserResponse = Depends(require_roles("admin", "clinician")),
) -> dict:
    return validate_h3_submission_service()
