from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import require_roles
from app.schemas.auth import UserResponse
from app.schemas.call_list import (
    AiPriorityDetailResponse,
    AiPriorityQueueResponse,
    CallListResponse,
    NormalRecordsResponse,
    PriorityContactAttemptRequest,
    PriorityContactAttemptResponse,
)
from app.services.prioritization_service import (
    build_ai_priority_queue,
    build_call_list,
    build_normal_records,
    get_ai_priority_detail,
    record_priority_contact_attempt,
)

router = APIRouter(prefix="/prioritization", tags=["Prioritization"])


@router.get("/weekly-call-list", response_model=CallListResponse)
def get_weekly_call_list(
    page: int = Query(default=1, ge=1, le=50),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team", "nurse")),
) -> CallListResponse:
    try:
        return build_call_list(page=page)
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


@router.get("/normal-records", response_model=NormalRecordsResponse)
def get_normal_records(
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> NormalRecordsResponse:
    try:
        return build_normal_records()
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail="The dataset or calibrated model file is unavailable.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Could not load normal records.",
        ) from exc


@router.get("/ai-queue", response_model=AiPriorityQueueResponse)
def get_ai_priority_queue_endpoint(
    priority_category: str | None = Query(default=None, pattern="^(CALL_FIRST|CALL_NEXT|CALL_LATER)$"),
    risk_category: str | None = Query(default=None, pattern="^(critical|high|moderate|low|normal)$"),
    call_window: str | None = Query(default=None, max_length=40),
    discharge_from: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    discharge_to: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    followup_status: str | None = Query(default=None, max_length=32),
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=200, ge=1, le=500),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team", "nurse")),
) -> AiPriorityQueueResponse:
    return build_ai_priority_queue(
        priority_category=priority_category,
        risk_category=risk_category,
        call_window=call_window,
        discharge_from=discharge_from,
        discharge_to=discharge_to,
        followup_status=followup_status,
        search=search,
        limit=limit,
    )


@router.get("/ai-queue/{patient_id}", response_model=AiPriorityDetailResponse)
def get_ai_priority_detail_endpoint(
    patient_id: str,
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "care_team", "nurse")),
) -> AiPriorityDetailResponse:
    return get_ai_priority_detail(patient_id, current_user)


@router.post("/ai-queue/{patient_id}/contact", response_model=PriorityContactAttemptResponse)
def record_priority_contact_endpoint(
    patient_id: str,
    payload: PriorityContactAttemptRequest,
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "care_team", "nurse")),
) -> PriorityContactAttemptResponse:
    return record_priority_contact_attempt(patient_id, payload, current_user)