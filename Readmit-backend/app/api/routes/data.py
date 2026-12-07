from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import require_roles
from app.repositories.patient_repository import (
    count_patient_records,
    list_patient_records,
)
from app.schemas.auth import UserResponse
from app.schemas.patient import PatientRecord, PatientRecordListResponse, SeedResponse
from app.services.data_service import seed_patient_records_from_csv

router = APIRouter(prefix="/data", tags=["Synthetic Data"])


@router.post("/seed", response_model=SeedResponse)
def seed_synthetic_data(
    _: UserResponse = Depends(require_roles("admin")),
) -> SeedResponse:
    try:
        inserted, existing, total = seed_patient_records_from_csv()
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail="Synthetic CSV dataset is unavailable.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Failed to seed synthetic patient records.",
        ) from exc

    return SeedResponse(
        inserted=inserted,
        existing=existing,
        total_in_collection=total,
        synthetic_data=True,
    )


@router.get("/patients", response_model=PatientRecordListResponse)
def get_synthetic_patients(
    limit: int = Query(default=20, ge=1, le=200),
    skip: int = Query(default=0, ge=0),
    _: UserResponse = Depends(require_roles("admin", "clinician")),
) -> PatientRecordListResponse:
    docs = list_patient_records(limit=limit, skip=skip)
    total = count_patient_records()
    return PatientRecordListResponse(
        total=total,
        synthetic_data=True,
        items=[PatientRecord(**doc) for doc in docs],
    )
