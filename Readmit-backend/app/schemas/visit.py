from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

AdmissionStatus = Literal[
    "normal_visit",
    "follow_up",
    "emergency",
    "admitted",
    "discharged",
    "outpatient",
    "observation",
    "telehealth",
]
DischargeDisposition = Literal[
    "home",
    "home_health",
    "other",
    "rehab",
    "skilled_nursing",
]


class PatientVisitCreateRequest(BaseModel):
    visit_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    discharge_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    department: str | None = Field(default=None, max_length=100)
    reason_for_visit: str = Field(min_length=2, max_length=300)
    disease_type: str | None = Field(default=None, max_length=100)
    admission_status: AdmissionStatus = "admitted"
    discharge_disposition: DischargeDisposition | None = None
    length_of_stay_days: int | None = Field(default=None, ge=1, le=365)
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=128)

    @field_validator("reason_for_visit")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 2:
            raise ValueError("reason_for_visit must be at least 2 characters.")
        return stripped

    @field_validator("department", "disease_type", "idempotency_key")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def validate_dates(self) -> "PatientVisitCreateRequest":
        if self.discharge_date is not None and self.discharge_date < self.visit_date:
            raise ValueError("discharge_date cannot be earlier than visit_date.")
        if self.admission_status == "discharged" and self.discharge_date is None:
            self.discharge_date = self.visit_date
        return self


class VisitPredictionSummary(BaseModel):
    id: str
    probability: float
    risk_tier: str
    model_name: str
    model_version: str
    created_at: datetime


class PatientVisitResponse(BaseModel):
    visit_id: str
    patient_id: str
    patient_name: str | None = None
    visit_number: int = Field(ge=1)
    visit_date: str
    discharge_date: str | None = None
    department: str | None = None
    reason_for_visit: str
    disease_type: str | None = None
    admission_status: AdmissionStatus
    discharge_disposition: DischargeDisposition | None = None
    length_of_stay_days: int | None = None
    is_30d_readmission: bool = False
    days_since_last_visit: int | None = None
    idempotent_replay: bool = False
    predictions: list[VisitPredictionSummary] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class PatientVisitListResponse(BaseModel):
    patient_id: str
    total_visits: int
    customer_type: Literal["new", "returning"]
    latest_visit_date: str | None = None
    current_admission_status: str | None = None
    readmission_30d_count: int = 0
    items: list[PatientVisitResponse]
    synthetic_data: bool = True


class PatientVisitCountResponse(BaseModel):
    patient_id: str
    total_visits: int
    customer_type: Literal["new", "returning"]
    customer_label: str
    latest_visit_date: str | None = None
    current_admission_status: str | None = None
    readmission_30d_count: int = 0


class RecentVisitsResponse(BaseModel):
    total: int
    limit: int
    skip: int
    items: list[PatientVisitResponse]
    synthetic_data: bool = True


class VisitDashboardSummaryResponse(BaseModel):
    total_unique_patients: int
    total_hospital_visits: int
    returning_patients: int
    new_patients: int
    patients_without_visits: int
    subsequent_visits: int
    readmissions_30d: int
    readmission_window_days: int = 30
    synthetic_data: bool = True
    notice: str
