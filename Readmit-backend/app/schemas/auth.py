from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.security import normalize_email

StaffRole = Literal["admin", "clinician", "care_team", "nurse", "pharmacist", "patient"]

PERSONAL_EMAIL_DOMAINS = {
    "gmail.com",
    "googlemail.com",
    "yahoo.com",
    "yahoo.co.in",
    "hotmail.com",
    "outlook.com",
    "live.com",
    "msn.com",
    "icloud.com",
    "me.com",
    "aol.com",
    "protonmail.com",
    "proton.me",
    "rediffmail.com",
}


def is_personal_email(email: str) -> bool:
    parts = email.strip().lower().rsplit("@", 1)
    if len(parts) != 2:
        return False
    return parts[1] in PERSONAL_EMAIL_DOMAINS


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    hospital_name: str | None = Field(default=None, max_length=160)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        stripped = value.strip()
        if "@" in stripped:
            return normalize_email(stripped)
        return stripped.upper()

    @field_validator("hospital_name")
    @classmethod
    def strip_hospital(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class PatientLoginRequest(BaseModel):
    patient_id: str = Field(min_length=2, max_length=64)

    @field_validator("patient_id")
    @classmethod
    def strip_patient_id(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Patient ID is required.")
        return stripped


class UserCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=256)
    role: StaffRole
    hospital_name: str | None = Field(default=None, max_length=160)
    patient_id: str | None = Field(default=None, max_length=64)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Name cannot be blank.")
        return stripped

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        stripped = value.strip()
        if "@" in stripped:
            return normalize_email(stripped)
        return stripped.upper()

    @field_validator("hospital_name")
    @classmethod
    def strip_hospital(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=256)
    role: StaffRole = "clinician"
    hospital_name: str | None = Field(default=None, max_length=160)
    patient_id: str | None = Field(default=None, max_length=64)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Name cannot be blank.")
        return stripped

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        stripped = value.strip()
        if "@" in stripped:
            return normalize_email(stripped)
        return stripped.upper()

    @field_validator("hospital_name")
    @classmethod
    def strip_hospital(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @model_validator(mode="after")
    def validate_clinician_requirements(self) -> "RegisterRequest":
        if self.role == "clinician":
            if not self.hospital_name or len(self.hospital_name) < 2:
                raise ValueError(
                    "Hospital or clinic name is required for Clinician accounts."
                )
            if is_personal_email(self.email):
                raise ValueError(
                    "Personal email addresses (such as @gmail.com, @yahoo.com, @hotmail.com, @outlook.com) "
                    "are not allowed for Clinician accounts. Please use your official clinic or hospital email."
                )
        if self.role == "patient":
            if not self.patient_id or not self.patient_id.strip():
                raise ValueError("Patient ID is required for Patient portal accounts.")
            self.patient_id = self.patient_id.strip()
        return self


class UserStatusUpdate(BaseModel):
    is_active: bool


class UserRoleUpdate(BaseModel):
    role: StaffRole


class UserResponse(BaseModel):
    id: str
    name: str
    email_normalized: str
    role: StaffRole
    hospital_name: str | None = None
    patient_id: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    last_login_at: datetime | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse
