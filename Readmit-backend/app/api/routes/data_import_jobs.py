from fastapi import APIRouter, Depends, Query, status

from app.api.deps import require_roles
from app.schemas.auth import UserResponse
from app.schemas.data_import_job import (
    DataImportJobCreate,
    DataImportJobListResponse,
    DataImportJobResponse,
    DataImportJobUpdate,
    ImportJobStatus,
)
from app.services.data_import_job_service import (
    create_import_job,
    get_import_job,
    get_import_jobs,
    run_synthetic_seed_job,
    update_import_job,
)

router = APIRouter(prefix="/data-import-jobs", tags=["Data Import Jobs"])


@router.post(
    "",
    response_model=DataImportJobResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_import_job_endpoint(
    payload: DataImportJobCreate,
    admin_user: UserResponse = Depends(require_roles("admin")),
) -> DataImportJobResponse:
    return create_import_job(payload, actor_id=admin_user.id)


@router.post(
    "/run-synthetic-seed",
    response_model=DataImportJobResponse,
    status_code=status.HTTP_201_CREATED,
)
def run_synthetic_seed_job_endpoint(
    dataset_label: str = Query(
        default="readmission_records_synthetic_csv",
        min_length=1,
        max_length=120,
    ),
    limit: int | None = Query(default=None, ge=1, le=50000),
    admin_user: UserResponse = Depends(require_roles("admin")),
) -> DataImportJobResponse:
    return run_synthetic_seed_job(
        dataset_label=dataset_label,
        actor_id=admin_user.id,
        limit=limit,
    )


@router.get("", response_model=DataImportJobListResponse)
def list_import_jobs_endpoint(
    status_filter: ImportJobStatus | None = Query(default=None, alias="status"),
    dataset_label: str | None = Query(default=None, min_length=1, max_length=120),
    limit: int = Query(default=50, ge=1, le=200),
    skip: int = Query(default=0, ge=0),
    _: UserResponse = Depends(require_roles("admin", "clinician")),
) -> DataImportJobListResponse:
    return get_import_jobs(
        status_filter=status_filter,
        dataset_label=dataset_label,
        limit=limit,
        skip=skip,
    )


@router.get("/{job_id}", response_model=DataImportJobResponse)
def get_import_job_endpoint(
    job_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician")),
) -> DataImportJobResponse:
    return get_import_job(job_id)


@router.patch("/{job_id}", response_model=DataImportJobResponse)
def update_import_job_endpoint(
    job_id: str,
    payload: DataImportJobUpdate,
    admin_user: UserResponse = Depends(require_roles("admin")),
) -> DataImportJobResponse:
    return update_import_job(job_id, payload, actor_id=admin_user.id)
