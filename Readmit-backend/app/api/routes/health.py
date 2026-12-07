from fastapi import APIRouter, HTTPException

from app.core.config import settings
from app.core.database import check_database_connection

router = APIRouter(tags=["Health"])


@router.get("/health")
def health_check() -> dict[str, str]:
    try:
        check_database_connection()
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Database connection failed",
        ) from exc

    return {
        "status": "ok",
        "app": settings.app_name,
        "database": "connected",
    }