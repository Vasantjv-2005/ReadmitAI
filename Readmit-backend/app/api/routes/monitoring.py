from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import require_roles
from app.schemas.auth import UserResponse
from app.schemas.monitoring import MonitoringPredictionsPage, MonitoringSummaryResponse
from app.services.monitoring_service import (
    get_monitoring_predictions,
    get_monitoring_summary,
)

router = APIRouter(prefix="/monitoring", tags=["Model Monitoring"])


@router.get("/summary", response_model=MonitoringSummaryResponse)
def read_monitoring_summary(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    model_name: str | None = Query(default=None, min_length=1, max_length=100),
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> MonitoringSummaryResponse:
    try:
        return get_monitoring_summary(
            start_date=start_date,
            end_date=end_date,
            model_name=model_name,
            actor_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/predictions", response_model=MonitoringPredictionsPage)
def read_monitoring_predictions(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    model_name: str | None = Query(default=None, min_length=1, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    skip: int = Query(default=0, ge=0),
    current_user: UserResponse = Depends(require_roles("admin")),
) -> MonitoringPredictionsPage:
    try:
        return get_monitoring_predictions(
            start_date=start_date,
            end_date=end_date,
            model_name=model_name,
            limit=limit,
            skip=skip,
            actor_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
