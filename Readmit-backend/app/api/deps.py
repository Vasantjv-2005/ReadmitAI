import secrets

from fastapi import Depends, HTTPException, Request, status
import jwt

from app.core.config import settings
from app.core.security import decode_access_token
from app.repositories.user_repository import get_user_by_id
from app.schemas.auth import StaffRole, UserResponse

SAFE_HTTP_METHODS = {"GET", "HEAD", "OPTIONS"}


def _extract_token_and_source(request: Request) -> tuple[str | None, bool]:
    """Return (token, used_cookie) from Authorization header or HttpOnly cookie."""
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip(), False

    cookie_token = request.cookies.get(settings.auth_cookie_name)
    if cookie_token:
        return cookie_token, True

    return None, False


def _verify_csrf_if_cookie(request: Request, used_cookie: bool) -> None:
    if not used_cookie or request.method in SAFE_HTTP_METHODS:
        return

    csrf_cookie = request.cookies.get(settings.csrf_cookie_name)
    csrf_header = request.headers.get("X-CSRF-Token")
    if not csrf_cookie or not csrf_header or not secrets.compare_digest(
        csrf_cookie, csrf_header
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed.",
        )


def get_current_user_with_claims(
    request: Request,
) -> tuple[UserResponse, dict]:
    token, used_cookie = _extract_token_and_source(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    _verify_csrf_if_cookie(request, used_cookie)

    try:
        claims = decode_access_token(token)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user_doc = get_user_by_id(claims["sub"])
    if user_doc is None or not user_doc.get("is_active", False):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = UserResponse(
        id=user_doc["id"],
        name=user_doc["name"],
        email_normalized=user_doc["email_normalized"],
        role=user_doc["role"],
        hospital_name=user_doc.get("hospital_name"),
        patient_id=user_doc.get("patient_id"),
        is_active=user_doc["is_active"],
        created_at=user_doc["created_at"],
        updated_at=user_doc["updated_at"],
        last_login_at=user_doc.get("last_login_at"),
    )
    return user, claims


def get_current_user(
    auth_data: tuple[UserResponse, dict] = Depends(get_current_user_with_claims),
) -> UserResponse:
    return auth_data[0]


def require_roles(*allowed_roles: StaffRole):
    """Enforce explicit RBAC allow-list; deny access by default."""

    def _role_dependency(
        current_user: UserResponse = Depends(get_current_user),
    ) -> UserResponse:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this resource.",
            )
        return current_user

    return _role_dependency
