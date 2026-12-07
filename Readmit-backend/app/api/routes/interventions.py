from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import require_roles
from app.schemas.auth import UserResponse
from app.schemas.intervention import (
    InterventionCreate,
    InterventionOutcomeSummary,
    InterventionResponse,
    InterventionUpdate,
)
from app.services.intervention_service import (
    InterventionNotFoundError,
    create_patient_intervention,
    get_intervention_outcome_summary,
    get_patient_intervention_history,
    get_patient_interventions,
    update_patient_intervention,
)

router = APIRouter(prefix="/interventions", tags=["Interventions"])


@router.get("/outcomes/summary", response_model=InterventionOutcomeSummary)
def get_outcomes_summary_endpoint(
    current_user: UserResponse = Depends(
        require_roles("admin", "clinician", "care_team")
    ),
) -> InterventionOutcomeSummary:
    return get_intervention_outcome_summary(actor_id=current_user.id)


@router.get("/history/{patient_id}", response_model=list[InterventionResponse])
def get_patient_history_endpoint(
    patient_id: str,
    limit: int = Query(default=100, ge=1, le=200),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> list[InterventionResponse]:
    return get_patient_intervention_history(patient_id=patient_id, limit=limit)


@router.post("", response_model=InterventionResponse, status_code=201)
def create_intervention_endpoint(
    payload: InterventionCreate,
    current_user: UserResponse = Depends(require_roles("admin", "care_team")),
) -> InterventionResponse:
    try:
        return create_patient_intervention(payload, actor_id=current_user.id)
    except InterventionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Failed to create intervention.",
        ) from exc


@router.get("", response_model=list[InterventionResponse])
def list_interventions_endpoint(
    patient_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> list[InterventionResponse]:
    return get_patient_interventions(
        patient_id=patient_id,
        status=status,
        limit=limit,
    )


@router.patch("/{intervention_id}", response_model=InterventionResponse)
def update_intervention_endpoint(
    intervention_id: str,
    payload: InterventionUpdate,
    current_user: UserResponse = Depends(require_roles("admin", "care_team")),
) -> InterventionResponse:
    try:
        updated = update_patient_intervention(
            intervention_id,
            payload,
            actor_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if updated is None:
        raise HTTPException(status_code=404, detail="Intervention not found.")
    return updated
