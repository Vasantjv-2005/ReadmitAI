from fastapi import HTTPException, status
from pymongo.errors import DuplicateKeyError

from app.core.security import (
    clear_failed_logins,
    create_access_token,
    hash_password,
    is_login_rate_limited,
    record_failed_login,
    revoke_token,
    verify_password,
)
from app.repositories.audit_repository import log_audit_event
from app.repositories.user_repository import (
    create_user,
    get_user_by_email,
    get_user_by_id,
    get_user_by_patient_id,
    list_users,
    update_last_login,
    update_user_role,
    update_user_status,
)
from app.schemas.auth import (
    RegisterRequest,
    TokenResponse,
    UserCreateRequest,
    UserResponse,
    is_personal_email,
)

GENERIC_LOGIN_ERROR = "Invalid email or password."


def _to_user_response(doc: dict) -> UserResponse:
    return UserResponse(
        id=doc["id"],
        name=doc["name"],
        email_normalized=doc["email_normalized"],
        role=doc["role"],
        hospital_name=doc.get("hospital_name"),
        patient_id=doc.get("patient_id"),
        is_active=doc["is_active"],
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
        last_login_at=doc.get("last_login_at"),
    )


def authenticate_user(
    email_normalized: str,
    password: str,
    client_ip: str = "unknown",
    hospital_name: str | None = None,
) -> TokenResponse:
    """Authenticate a staff user with rate limiting and generic error messages."""
    rate_key = f"{client_ip}:{email_normalized}"
    if is_login_rate_limited(rate_key):
        log_audit_event(
            event_type="login_rate_limited",
            resource_type="users",
            status="failure",
            metadata={"reason": "rate_limit_exceeded"},
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please try again later.",
        )

    user_doc = (
        get_user_by_email(email_normalized)
        if "@" in email_normalized
        else get_user_by_patient_id(email_normalized)
    )
    if user_doc is None or not verify_password(password, user_doc["password_hash"]):
        record_failed_login(rate_key)
        log_audit_event(
            event_type="login_failed",
            resource_type="users",
            resource_id=user_doc["id"] if user_doc else None,
            status="failure",
            metadata={"reason": "invalid_credentials"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_LOGIN_ERROR,
        )

    if not user_doc.get("is_active", False):
        record_failed_login(rate_key)
        log_audit_event(
            event_type="login_failed",
            resource_type="users",
            resource_id=user_doc["id"],
            status="failure",
            metadata={"reason": "inactive_account"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_LOGIN_ERROR,
        )

    if user_doc.get("role") == "clinician" and is_personal_email(email_normalized):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Personal email addresses are not allowed for Clinician accounts. "
                "Please use your official clinic or hospital email."
            ),
        )

    stored_hospital = (user_doc.get("hospital_name") or "").strip()
    if stored_hospital:
        provided_hospital = (hospital_name or "").strip()
        if not provided_hospital or provided_hospital.lower() != stored_hospital.lower():
            record_failed_login(rate_key)
            log_audit_event(
                event_type="login_failed",
                resource_type="users",
                resource_id=user_doc["id"],
                status="failure",
                metadata={"reason": "hospital_name_mismatch"},
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid hospital/clinic name, email, or password.",
            )

    clear_failed_logins(rate_key)
    update_last_login(user_doc["id"])
    refreshed = get_user_by_id(user_doc["id"]) or user_doc

    access_token, _, expires_in = create_access_token(
        user_id=refreshed["id"],
        role=refreshed["role"],
    )
    log_audit_event(
        event_type="login_success",
        resource_type="users",
        resource_id=refreshed["id"],
        status="success",
        metadata={"role": refreshed["role"]},
    )
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=_to_user_response(refreshed),
    )


def logout_user(
    jti: str | None,
    exp: float | None,
    user_id: str | None,
) -> None:
    """Revoke the current access token JTI and record logout audit event."""
    if jti:
        revoke_token(jti, exp)
    log_audit_event(
        event_type="logout",
        resource_type="users",
        resource_id=user_id,
        status="success",
        metadata={},
    )


def authenticate_patient_by_id(
    patient_id: str,
    client_ip: str = "unknown",
) -> TokenResponse:
    """Authenticate a patient portal user using their verified Patient ID only."""
    from secrets import token_urlsafe
    from app.core.database import database
    from app.repositories.patient_repository import get_patient_record

    pid_input = patient_id.strip()
    rate_key = f"{client_ip}:patient:{pid_input.upper()}"
    if is_login_rate_limited(rate_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please try again later.",
        )

    patient_rec = get_patient_record(pid_input) or get_patient_record(pid_input.upper())
    if patient_rec is None:
        patient_rec = database["patient_records"].find_one(
            {"patient_id": {"$regex": f"^{pid_input}$", "$options": "i"}},
            {"_id": 0},
        )
    if patient_rec is None:
        record_failed_login(rate_key)
        log_audit_event(
            event_type="patient_login_failed",
            resource_type="users",
            status="failure",
            metadata={"reason": "patient_id_not_found"},
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient ID not found. Please check your Patient ID and try again.",
        )

    canonical_pid = patient_rec["patient_id"]
    user_doc = get_user_by_patient_id(canonical_pid)
    if user_doc is None:
        synthetic_email = f"{canonical_pid.lower()}@patient.readmit.local"
        existing_email = get_user_by_email(synthetic_email)
        if existing_email is not None:
            user_doc = existing_email
        else:
            user_doc = create_user(
                name=patient_rec.get("patient_name") or canonical_pid,
                email_normalized=synthetic_email,
                password_hash=hash_password(token_urlsafe(24)),
                role="patient",
                is_active=True,
                patient_id=canonical_pid,
            )

    if not user_doc.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This patient portal account is inactive.",
        )

    clear_failed_logins(rate_key)
    update_last_login(user_doc["id"])
    access_token, _, expires_in = create_access_token(
        user_id=user_doc["id"],
        role="patient",
    )
    log_audit_event(
        event_type="patient_login_success",
        resource_type="users",
        resource_id=user_doc["id"],
        status="success",
        metadata={"role": "patient", "patient_id": canonical_pid},
    )
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=_to_user_response(user_doc),
    )


def create_staff_account(
    payload: UserCreateRequest,
    actor_id: str | None = None,
) -> UserResponse:
    """Create a new staff user account (admin or bootstrap CLI only)."""
    if get_user_by_email(payload.email) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    resolved_patient_id = payload.patient_id
    if payload.role == "patient":
        from app.repositories.patient_repository import get_patient_record

        if not payload.patient_id or not payload.patient_id.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Patient ID is required for Patient portal accounts.",
            )
        patient_rec = get_patient_record(payload.patient_id.strip()) or get_patient_record(payload.patient_id.strip().upper())
        if patient_rec is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Patient ID '{payload.patient_id.strip()}' was not found.",
            )
        resolved_patient_id = patient_rec["patient_id"]

    password_hash = hash_password(payload.password)
    try:
        created = create_user(
            name=payload.name,
            email_normalized=payload.email,
            password_hash=password_hash,
            role=payload.role,
            is_active=payload.is_active,
            hospital_name=payload.hospital_name,
            patient_id=resolved_patient_id,
        )
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc

    log_audit_event(
        event_type="staff_account_created",
        resource_type="users",
        resource_id=created["id"],
        status="success",
        metadata={"actor_id": actor_id, "role": created["role"]},
    )
    return _to_user_response(created)


def register_staff_account(payload: RegisterRequest) -> TokenResponse:
    """Create a new staff account in MongoDB and issue an access token."""
    user = create_staff_account(
        UserCreateRequest(
            name=payload.name,
            email=payload.email,
            password=payload.password,
            role=payload.role,
            hospital_name=payload.hospital_name,
            patient_id=payload.patient_id,
            is_active=True,
        ),
        actor_id="self_registration",
    )
    update_last_login(user.id)
    access_token, _, expires_in = create_access_token(
        user_id=user.id,
        role=user.role,
    )
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=user,
    )


def list_staff_accounts(limit: int = 100) -> list[UserResponse]:
    """List all staff accounts without password hashes."""
    return [_to_user_response(doc) for doc in list_users(limit=limit)]


def change_user_status(
    user_id: str,
    is_active: bool,
    actor_id: str,
) -> UserResponse:
    """Activate or deactivate a staff account and record an audit event."""
    if user_id == actor_id and not is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot deactivate their own account.",
        )

    updated = update_user_status(user_id, is_active)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Staff user not found.",
        )

    log_audit_event(
        event_type="staff_status_changed",
        resource_type="users",
        resource_id=updated["id"],
        status="success",
        metadata={"actor_id": actor_id, "is_active": updated["is_active"]},
    )
    return _to_user_response(updated)


def change_user_role(
    user_id: str,
    role: str,
    actor_id: str,
) -> UserResponse:
    """Update a staff user's role and record an audit event."""
    updated = update_user_role(user_id, role)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Staff user not found.",
        )

    log_audit_event(
        event_type="staff_role_changed",
        resource_type="users",
        resource_id=updated["id"],
        status="success",
        metadata={"actor_id": actor_id, "role": updated["role"]},
    )
    return _to_user_response(updated)
