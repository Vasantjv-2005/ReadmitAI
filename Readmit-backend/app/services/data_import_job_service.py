from fastapi import HTTPException, status

from app.repositories.audit_repository import log_audit_event
from app.repositories.data_import_job_repository import (
    create_data_import_job,
    get_data_import_job_by_job_id,
    list_data_import_jobs,
    update_data_import_job,
)
from app.schemas.data_import_job import (
    VALID_IMPORT_JOB_TRANSITIONS,
    DataImportJobCreate,
    DataImportJobListResponse,
    DataImportJobResponse,
    DataImportJobUpdate,
)
from app.services.data_service import seed_patient_records_from_csv


def create_import_job(
    payload: DataImportJobCreate,
    actor_id: str,
) -> DataImportJobResponse:
    doc = create_data_import_job(
        dataset_label=payload.dataset_label,
        source_type=payload.source_type,
        triggered_by=actor_id,
    )
    log_audit_event(
        event_type="data_import_job_created",
        resource_type="data_import_jobs",
        resource_id=doc["job_id"],
        status="success",
        metadata={"actor_id": actor_id, "dataset_label": doc["dataset_label"]},
    )
    return DataImportJobResponse(**doc)


def get_import_job(job_id: str) -> DataImportJobResponse:
    doc = get_data_import_job_by_job_id(job_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Data import job not found.",
        )
    return DataImportJobResponse(**doc)


def get_import_jobs(
    status_filter: str | None = None,
    dataset_label: str | None = None,
    limit: int = 50,
    skip: int = 0,
) -> DataImportJobListResponse:
    total, docs = list_data_import_jobs(
        status=status_filter,
        dataset_label=dataset_label,
        limit=limit,
        skip=skip,
    )
    return DataImportJobListResponse(
        total=total,
        limit=limit,
        skip=skip,
        items=[DataImportJobResponse(**doc) for doc in docs],
    )


def update_import_job(
    job_id: str,
    payload: DataImportJobUpdate,
    actor_id: str,
) -> DataImportJobResponse:
    existing = get_data_import_job_by_job_id(job_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Data import job not found.",
        )

    current_status = existing["status"]
    if payload.status == current_status:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Import job is already '{current_status}'.",
        )

    allowed = VALID_IMPORT_JOB_TRANSITIONS.get(current_status, set())
    if payload.status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Invalid job status transition from '{current_status}' "
                f"to '{payload.status}'."
            ),
        )

    updated = update_data_import_job(job_id, payload.model_dump())
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Data import job not found.",
        )

    log_audit_event(
        event_type="data_import_job_updated",
        resource_type="data_import_jobs",
        resource_id=updated["job_id"],
        status="success" if updated["status"] != "failed" else "failure",
        metadata={"actor_id": actor_id, "status": updated["status"]},
    )
    return DataImportJobResponse(**updated)


def run_synthetic_seed_job(
    dataset_label: str,
    actor_id: str,
    limit: int | None = None,
) -> DataImportJobResponse:
    """
    Create and execute a synthetic CSV seed import job synchronously,
    recording counts or a safe error summary on failure.
    """
    job = create_data_import_job(
        dataset_label=dataset_label,
        source_type="synthetic_csv",
        triggered_by=actor_id,
    )
    job_id = job["job_id"]
    update_data_import_job(job_id, {"status": "running"})

    try:
        inserted, existing, _ = seed_patient_records_from_csv(limit=limit)
    except FileNotFoundError:
        failed = update_data_import_job(
            job_id,
            {
                "status": "failed",
                "error_summary": "Synthetic CSV dataset file is unavailable.",
            },
        )
        log_audit_event(
            event_type="data_import_job_failed",
            resource_type="data_import_jobs",
            resource_id=job_id,
            status="failure",
            metadata={"actor_id": actor_id, "reason": "dataset_unavailable"},
        )
        return DataImportJobResponse(**failed)
    except ValueError as exc:
        failed = update_data_import_job(
            job_id,
            {
                "status": "failed",
                "error_summary": f"Dataset validation failed: {str(exc)[:220]}",
            },
        )
        log_audit_event(
            event_type="data_import_job_failed",
            resource_type="data_import_jobs",
            resource_id=job_id,
            status="failure",
            metadata={"actor_id": actor_id, "reason": "validation_error"},
        )
        return DataImportJobResponse(**failed)
    except Exception:
        failed = update_data_import_job(
            job_id,
            {
                "status": "failed",
                "error_summary": "Unexpected error while seeding synthetic records.",
            },
        )
        log_audit_event(
            event_type="data_import_job_failed",
            resource_type="data_import_jobs",
            resource_id=job_id,
            status="failure",
            metadata={"actor_id": actor_id, "reason": "unexpected_error"},
        )
        return DataImportJobResponse(**failed)

    completed = update_data_import_job(
        job_id,
        {
            "status": "completed",
            "total_rows_read": inserted + existing,
            "inserted_count": inserted,
            "existing_count": existing,
        },
    )
    log_audit_event(
        event_type="data_import_job_completed",
        resource_type="data_import_jobs",
        resource_id=job_id,
        status="success",
        metadata={
            "actor_id": actor_id,
            "inserted": inserted,
            "existing": existing,
        },
    )
    return DataImportJobResponse(**completed)
