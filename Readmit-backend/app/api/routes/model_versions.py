from fastapi import APIRouter, Depends, Query, status

from app.api.deps import require_roles
from app.schemas.auth import UserResponse
from app.schemas.model_version import (
    ModelVersionCreate,
    ModelVersionListResponse,
    ModelVersionResponse,
    ModelVersionStatus,
    ModelVersionStatusUpdate,
)
from app.services.model_version_service import (
    change_model_version_status,
    get_model_version,
    get_model_versions,
    register_model_version,
)

router = APIRouter(prefix="/model-versions", tags=["Model Version Registry"])


@router.post(
    "",
    response_model=ModelVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_model_version_endpoint(
    payload: ModelVersionCreate,
    admin_user: UserResponse = Depends(require_roles("admin")),
) -> ModelVersionResponse:
    return register_model_version(payload, actor_id=admin_user.id)


@router.get("", response_model=ModelVersionListResponse)
def list_model_versions_endpoint(
    model_name: str | None = Query(default=None, min_length=1, max_length=100),
    status_filter: ModelVersionStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    skip: int = Query(default=0, ge=0),
    _: UserResponse = Depends(require_roles("admin", "clinician")),
) -> ModelVersionListResponse:
    return get_model_versions(
        model_name=model_name,
        status_filter=status_filter,
        limit=limit,
        skip=skip,
    )


@router.get("/{version_id}", response_model=ModelVersionResponse)
def get_model_version_endpoint(
    version_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician")),
) -> ModelVersionResponse:
    return get_model_version(version_id)


@router.patch("/{version_id}/status", response_model=ModelVersionResponse)
def update_model_version_status_endpoint(
    version_id: str,
    payload: ModelVersionStatusUpdate,
    admin_user: UserResponse = Depends(require_roles("admin")),
) -> ModelVersionResponse:
    return change_model_version_status(
        version_id=version_id,
        payload=payload,
        actor_id=admin_user.id,
    )
