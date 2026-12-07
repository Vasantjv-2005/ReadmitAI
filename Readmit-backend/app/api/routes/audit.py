from fastapi import APIRouter, Depends, Query

from app.api.deps import require_roles
from app.repositories.audit_repository import list_audit_events
from app.schemas.auth import UserResponse

router = APIRouter(prefix="/audit", tags=["Audit Events"])


@router.get("/events")
def get_audit_events(
    event_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    _: UserResponse = Depends(require_roles("admin")),
) -> list[dict]:
    return list_audit_events(event_type=event_type, limit=limit)
