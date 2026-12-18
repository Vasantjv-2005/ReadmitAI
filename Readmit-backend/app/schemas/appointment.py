from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

AppointmentStatus = Literal["pending_booking", "scheduled", "completed", "cancelled", "rescheduled"]
AppointmentType = Literal[
    "follow_up",
    "medication_review",
    "post_discharge_call",
    "specialist_consultation",
]


class AppointmentInitiateRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=64)
    appointment_type: AppointmentType = "follow_up"
    source_module: str = Field(default="appointments_page", max_length=60)
    notes: str | None = Field(default=None, max_length=300)


class AppointmentInitiateResponse(BaseModel):
    appointment_id: str
    patient_id: str
    appointment_type: AppointmentType
    status: AppointmentStatus
    booking_token: str
    embed_url: str
    fallback_url: str
    message: str


class AppointmentUpdateRequest(BaseModel):
    status: AppointmentStatus | None = None
    appointment_type: AppointmentType | None = None
    scheduled_start: datetime | None = None
    scheduled_end: datetime | None = None
    notes: str | None = Field(default=None, max_length=300)


class AppointmentResponse(BaseModel):
    appointment_id: str
    patient_id: str
    patient_display: str | None = None
    appointment_type: AppointmentType
    status: AppointmentStatus
    booking_token: str
    calcom_booking_uid: str | None = None
    scheduled_start: datetime | None = None
    scheduled_end: datetime | None = None
    source_module: str
    created_by: str
    notes: str | None = None
    created_at: datetime
    updated_at: datetime
