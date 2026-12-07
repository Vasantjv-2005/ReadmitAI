from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_roles
from app.schemas.auth import UserResponse
from app.schemas.call_list import CallListResponse
from app.services.prioritization_service import build_call_list

router = APIRouter(prefix="/prioritization", tags=["Prioritization"])


@router.get("/weekly-call-list", response_model=CallListResponse)
def get_weekly_call_list(
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> CallListResponse:
    try:
        return build_call_list()
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail="The dataset or calibrated model file is unavailable.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Could not build the synthetic prioritization list.",
        ) from exc