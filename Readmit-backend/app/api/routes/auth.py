from fastapi import APIRouter, Depends, Request, Response, status
import jwt

from app.api.deps import (
    _extract_token_and_source,
    get_current_user,
    require_roles,
)
from app.core.config import settings
from app.core.security import decode_access_token, generate_csrf_token
from app.schemas.auth import (
    LoginRequest,
    PatientLoginRequest,
    RegisterRequest,
    TokenResponse,
    UserCreateRequest,
    UserResponse,
    UserRoleUpdate,
    UserStatusUpdate,
)
from app.services.auth_service import (
    authenticate_patient_by_id,
    authenticate_user,
    change_user_role,
    change_user_status,
    create_staff_account,
    list_staff_accounts,
    logout_user,
    register_staff_account,
)

router = APIRouter(prefix="/auth", tags=["Authentication & Staff RBAC"])


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
) -> TokenResponse:
    client_ip = request.client.host if request.client else "unknown"
    token_response = authenticate_user(
        email_normalized=payload.email,
        password=payload.password,
        client_ip=client_ip,
        hospital_name=payload.hospital_name,
    )

    csrf_token = generate_csrf_token()
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token_response.access_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=token_response.expires_in,
        path="/",
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=token_response.expires_in,
        path="/",
    )
    return token_response


@router.post("/patient-login", response_model=TokenResponse)
def patient_login(
    payload: PatientLoginRequest,
    request: Request,
    response: Response,
) -> TokenResponse:
    client_ip = request.client.host if request.client else "unknown"
    token_response = authenticate_patient_by_id(
        patient_id=payload.patient_id,
        client_ip=client_ip,
    )

    csrf_token = generate_csrf_token()
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token_response.access_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=token_response.expires_in,
        path="/",
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=token_response.expires_in,
        path="/",
    )
    return token_response


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    payload: RegisterRequest,
    response: Response,
) -> TokenResponse:
    token_response = register_staff_account(payload)
    csrf_token = generate_csrf_token()
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token_response.access_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=token_response.expires_in,
        path="/",
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=token_response.expires_in,
        path="/",
    )
    return token_response


@router.post("/logout")
def logout(request: Request, response: Response) -> dict[str, str]:
    token, _ = _extract_token_and_source(request)
    jti = None
    exp = None
    user_id = None
    if token:
        try:
            claims = decode_access_token(token)
            jti = claims.get("jti")
            exp = claims.get("exp")
            user_id = claims.get("sub")
        except jwt.PyJWTError:
            pass

    logout_user(jti=jti, exp=exp, user_id=user_id)
    response.delete_cookie(key=settings.auth_cookie_name, path="/")
    response.delete_cookie(key=settings.csrf_cookie_name, path="/")
    return {"status": "logged_out"}


@router.get("/me", response_model=UserResponse)
def get_me(current_user: UserResponse = Depends(get_current_user)) -> UserResponse:
    return current_user


@router.post(
    "/users",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_user_endpoint(
    payload: UserCreateRequest,
    admin_user: UserResponse = Depends(require_roles("admin")),
) -> UserResponse:
    return create_staff_account(payload, actor_id=admin_user.id)


@router.get("/users", response_model=list[UserResponse])
def list_users_endpoint(
    _: UserResponse = Depends(require_roles("admin")),
) -> list[UserResponse]:
    return list_staff_accounts()


@router.patch("/users/{user_id}/status", response_model=UserResponse)
def update_user_status_endpoint(
    user_id: str,
    payload: UserStatusUpdate,
    admin_user: UserResponse = Depends(require_roles("admin")),
) -> UserResponse:
    return change_user_status(
        user_id=user_id,
        is_active=payload.is_active,
        actor_id=admin_user.id,
    )


@router.patch("/users/{user_id}/role", response_model=UserResponse)
def update_user_role_endpoint(
    user_id: str,
    payload: UserRoleUpdate,
    admin_user: UserResponse = Depends(require_roles("admin")),
) -> UserResponse:
    return change_user_role(
        user_id=user_id,
        role=payload.role,
        actor_id=admin_user.id,
    )
