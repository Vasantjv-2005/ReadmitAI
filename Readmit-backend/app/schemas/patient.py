from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.visit import PatientVisitResponse

PatientStatus = Literal["active", "discharged", "follow_up", "inactive"]


def _validate_photo_value(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    if stripped.startswith(("data:image/png;base64,", "data:image/jpeg;base64,", "data:image/jpg;base64,", "data:image/webp;base64,", "data:image/gif;base64,", "http://", "https://")):
        return stripped
    raise ValueError("patient_photo must be a valid image data URL or HTTP(S) URL.")


class PatientRecord(BaseModel):
    patient_id: str = Field(min_length=1)
    patient_name: str | None = Field(default=None, max_length=100)
    patient_photo: str | None = Field(default=None, max_length=2_000_000)
    disease_type: str | None = Field(default=None, max_length=100)
    status: PatientStatus = "discharged"
    discharge_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    primary_phone: str | None = Field(default=None, max_length=32)
    alternate_phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=160)
    emergency_contact_name: str | None = Field(default=None, max_length=100)
    emergency_contact_phone: str | None = Field(default=None, max_length=32)
    emergency_contact_relation: str | None = Field(default=None, max_length=60)
    current_address: str | None = Field(default=None, max_length=300)
    allergies: list[str] = Field(default_factory=list)
    ongoing_treatments: list[str] = Field(default_factory=list)
    surgical_history: list[str] = Field(default_factory=list)
    age: int = Field(ge=0, le=120)
    sex: Literal["female", "male"]
    payer: Literal["Medicaid", "Medicare", "Other", "Private", "Self-pay"]
    prior_admissions_12m: int = Field(ge=0)
    ed_visits_12m: int = Field(ge=0)
    chronic_condition_count: int = Field(ge=0)
    length_of_stay_days: int = Field(ge=1)
    medication_count: int = Field(ge=0)
    discharge_disposition: Literal[
        "home",
        "home_health",
        "other",
        "rehab",
        "skilled_nursing",
    ]
    follow_up_scheduled: int = Field(ge=0, le=1)
    readmitted_30d: int = Field(ge=0, le=1)
    synthetic_record: Literal[True] = True
    created_at: datetime | None = None
    updated_at: datetime | None = None
    latest_probability: float | None = None
    risk_tier: str | None = None
    visit_count: int = 0
    customer_type: Literal["new", "returning"] = "new"
    last_visit_date: str | None = None
    current_admission_status: str | None = None


class PatientCreateRequest(BaseModel):
    patient_name: str = Field(min_length=2, max_length=100)
    patient_id: str | None = Field(default=None, min_length=3, max_length=40)
    patient_photo: str | None = Field(default=None, max_length=2_000_000)
    disease_type: str | None = Field(default=None, max_length=100)
    status: PatientStatus = "discharged"
    discharge_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    primary_phone: str | None = Field(default=None, max_length=32)
    alternate_phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=160)
    emergency_contact_name: str | None = Field(default=None, max_length=100)
    emergency_contact_phone: str | None = Field(default=None, max_length=32)
    emergency_contact_relation: str | None = Field(default=None, max_length=60)
    current_address: str | None = Field(default=None, max_length=300)
    allergies: list[str] = Field(default_factory=list)
    ongoing_treatments: list[str] = Field(default_factory=list)
    surgical_history: list[str] = Field(default_factory=list)
    age: int = Field(ge=0, le=120)
    sex: Literal["female", "male"]
    payer: Literal["Medicaid", "Medicare", "Other", "Private", "Self-pay"]
    prior_admissions_12m: int = Field(ge=0, default=0)
    ed_visits_12m: int = Field(ge=0, default=0)
    chronic_condition_count: int = Field(ge=0, default=0)
    length_of_stay_days: int = Field(ge=1, default=1)
    medication_count: int = Field(ge=0, default=0)
    discharge_disposition: Literal[
        "home",
        "home_health",
        "other",
        "rehab",
        "skilled_nursing",
    ] = "home"
    follow_up_scheduled: int = Field(ge=0, le=1, default=0)
    readmitted_30d: int = Field(ge=0, le=1, default=0)
    primary_phone: str | None = Field(default=None, max_length=32)
    alternate_phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=160)
    emergency_contact_name: str | None = Field(default=None, max_length=100)
    emergency_contact_phone: str | None = Field(default=None, max_length=32)
    emergency_contact_relation: str | None = Field(default=None, max_length=60)
    current_address: str | None = Field(default=None, max_length=300)
    allergies: list[str] = Field(default_factory=list)
    ongoing_treatments: list[str] = Field(default_factory=list)
    surgical_history: list[str] = Field(default_factory=list)

    @field_validator("patient_name")
    @classmethod
    def validate_patient_name(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 2:
            raise ValueError("patient_name must be at least 2 characters.")
        return stripped

    @field_validator("patient_photo")
    @classmethod
    def validate_patient_photo(cls, value: str | None) -> str | None:
        return _validate_photo_value(value)


class PatientUpdateRequest(BaseModel):
    patient_name: str | None = Field(default=None, min_length=2, max_length=100)
    patient_photo: str | None = Field(default=None, max_length=2_000_000)
    disease_type: str | None = Field(default=None, max_length=100)
    status: PatientStatus | None = None
    follow_up_scheduled: int | None = Field(default=None, ge=0, le=1)
    discharge_disposition: Literal[
        "home",
        "home_health",
        "other",
        "rehab",
        "skilled_nursing",
    ] | None = None
    medication_count: int | None = Field(default=None, ge=0)
    primary_phone: str | None = Field(default=None, max_length=32)
    alternate_phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=160)
    emergency_contact_name: str | None = Field(default=None, max_length=100)
    emergency_contact_phone: str | None = Field(default=None, max_length=32)
    emergency_contact_relation: str | None = Field(default=None, max_length=60)
    current_address: str | None = Field(default=None, max_length=300)
    allergies: list[str] | None = None
    ongoing_treatments: list[str] | None = None
    surgical_history: list[str] | None = None

    @field_validator("patient_name")
    @classmethod
    def validate_optional_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if len(stripped) < 2:
            raise ValueError("patient_name must be at least 2 characters.")
        return stripped

    @field_validator("patient_photo")
    @classmethod
    def validate_optional_photo(cls, value: str | None) -> str | None:
        return _validate_photo_value(value)


class PatientRecordListResponse(BaseModel):
    total: int
    limit: int = 50
    skip: int = 0
    synthetic_data: bool = True
    items: list[PatientRecord]


class PatientNoteCreate(BaseModel):
    content: str = Field(min_length=1, max_length=1000)

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Note content cannot be blank.")
        return stripped


class PatientNoteUpdate(BaseModel):
    content: str = Field(min_length=1, max_length=1000)

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Note content cannot be blank.")
        return stripped


class PatientNoteResponse(BaseModel):
    id: str
    patient_id: str
    content: str
    author_id: str
    author_name: str
    author_role: str
    created_at: datetime
    updated_at: datetime


class PatientPredictionItem(BaseModel):
    id: str
    patient_id: str | None = None
    visit_id: str | None = None
    patient_name: str | None = None
    disease_type: str | None = None
    probability: float
    risk_tier: str
    model_name: str
    model_version: str
    created_at: datetime


class RiskOverview(BaseModel):
    latest_probability: float | None = None
    risk_category: str
    prediction_date: datetime | None = None
    model_name: str
    model_version: str
    predictions: list[PatientPredictionItem]


class TimelineEvent(BaseModel):
    event_type: str
    title: str
    description: str
    timestamp: str
    source_collection: str


class VisitOverview(BaseModel):
    total_visits: int = 0
    total_admissions: int = 0
    previous_readmissions: int = 0
    customer_type: Literal["new", "returning"] = "new"
    customer_label: str = "New Customer"
    latest_visit_date: str | None = None
    latest_discharge_date: str | None = None
    current_admission_status: str | None = None
    readmission_30d_count: int = 0


class EmergencyContactInfo(BaseModel):
    name: str | None = None
    phone: str | None = None
    relation: str | None = None


class PatientContactResponse(BaseModel):
    patient_id: str
    patient_name: str | None = None
    primary_phone: str | None = None
    alternate_phone: str | None = None
    email: str | None = None
    emergency_contact: EmergencyContactInfo | None = None
    current_address: str | None = None
    authorized_for_sensitive: bool = True


class ContactActionRequest(BaseModel):
    action: Literal["call_initiated", "phone_copied", "email_initiated", "appointment_shortcut"]
    channel: str | None = Field(default=None, max_length=40)
    source_module: str = Field(default="risk_explainability", max_length=64)


class MedicalHistoryRecord(BaseModel):
    record_id: str
    category: str
    title: str
    details: str
    date: str
    source: str
    document_id: str | None = None


class MedicalHistoryBundle(BaseModel):
    diagnoses: list[MedicalHistoryRecord] = Field(default_factory=list)
    admissions: list[MedicalHistoryRecord] = Field(default_factory=list)
    surgical_history: list[MedicalHistoryRecord] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)
    ongoing_treatments: list[str] = Field(default_factory=list)
    medications: list[MedicalHistoryRecord] = Field(default_factory=list)
    consultations: list[MedicalHistoryRecord] = Field(default_factory=list)
    reports_and_prescriptions: list[MedicalHistoryRecord] = Field(default_factory=list)
    chronological_records: list[MedicalHistoryRecord] = Field(default_factory=list)


class Patient360Response(BaseModel):
    patient: PatientRecord
    risk_overview: RiskOverview
    visit_summary: VisitOverview
    visits: list[PatientVisitResponse] = Field(default_factory=list)
    medical_history: MedicalHistoryBundle = Field(default_factory=MedicalHistoryBundle)
    interventions: list[dict]
    feedback: list[dict]
    notes: list[PatientNoteResponse]
    timeline: list[TimelineEvent]
    synthetic_data: bool = True
    notice: str


class PatientSelfHistoryResponse(BaseModel):
    patient_id: str
    patient_name: str | None = None
    disease_type: str | None = None
    visit_summary: VisitOverview
    visits: list[PatientVisitResponse] = Field(default_factory=list)
    medical_history: MedicalHistoryBundle = Field(default_factory=MedicalHistoryBundle)
    timeline: list[TimelineEvent] = Field(default_factory=list)


class SeedResponse(BaseModel):
    inserted: int
    existing: int
    total_in_collection: int
    synthetic_data: bool = True
