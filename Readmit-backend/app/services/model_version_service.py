from fastapi import HTTPException, status
from pymongo.errors import DuplicateKeyError

from app.repositories.audit_repository import log_audit_event
from app.repositories.model_version_repository import (
    create_model_version,
    deactivate_active_versions,
    get_model_version_by_id,
    list_model_versions,
    update_model_version_status,
)
from app.schemas.model_version import (
    VALID_MODEL_STATUS_TRANSITIONS,
    ModelVersionCreate,
    ModelVersionListResponse,
    ModelVersionResponse,
    ModelVersionStatusUpdate,
)


def register_model_version(
    payload: ModelVersionCreate,
    actor_id: str | None = None,
) -> ModelVersionResponse:
    """Register a new model version; if active, deprecate any prior active version first."""
    if payload.status == "active":
        deactivate_active_versions(payload.model_name)

    try:
        doc = create_model_version(payload.model_dump())
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Model version '{payload.model_name}:{payload.version}' "
                "already exists or an active version conflict occurred."
            ),
        ) from exc

    log_audit_event(
        event_type="model_version_registered",
        resource_type="model_versions",
        resource_id=doc["id"],
        status="success",
        metadata={
            "actor_id": actor_id,
            "model_name": doc["model_name"],
            "version": doc["version"],
            "status": doc["status"],
        },
    )
    return ModelVersionResponse(**doc)


def get_model_version(version_id: str) -> ModelVersionResponse:
    doc = get_model_version_by_id(version_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Model version not found.",
        )
    return ModelVersionResponse(**doc)


def get_model_versions(
    model_name: str | None = None,
    status_filter: str | None = None,
    limit: int = 50,
    skip: int = 0,
) -> ModelVersionListResponse:
    total, docs = list_model_versions(
        model_name=model_name,
        status=status_filter,
        limit=limit,
        skip=skip,
    )
    return ModelVersionListResponse(
        total=total,
        limit=limit,
        skip=skip,
        items=[ModelVersionResponse(**doc) for doc in docs],
    )


def change_model_version_status(
    version_id: str,
    payload: ModelVersionStatusUpdate,
    actor_id: str | None = None,
) -> ModelVersionResponse:
    """Transition a model version's lifecycle status safely."""
    existing = get_model_version_by_id(version_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Model version not found.",
        )

    current_status = existing["status"]
    if payload.status == current_status:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Model version is already '{current_status}'.",
        )

    allowed = VALID_MODEL_STATUS_TRANSITIONS.get(current_status, set())
    if payload.status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Invalid status transition from '{current_status}' "
                f"to '{payload.status}'."
            ),
        )

    if payload.status == "active":
        deactivate_active_versions(existing["model_name"])

    try:
        updated = update_model_version_status(
            version_id=version_id,
            status=payload.status,
            notes=payload.notes,
        )
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Another active version already exists for this model_name.",
        ) from exc

    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Model version not found.",
        )

    log_audit_event(
        event_type="model_version_status_changed",
        resource_type="model_versions",
        resource_id=updated["id"],
        status="success",
        metadata={
            "actor_id": actor_id,
            "model_name": updated["model_name"],
            "version": updated["version"],
            "status": updated["status"],
        },
    )
    return ModelVersionResponse(**updated)
