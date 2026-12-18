from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

DocumentCategory = Literal[
    "Blood Test Reports",
    "CT Scan Reports",
    "MRI Reports",
    "X-Ray Reports",
    "Ultrasound Reports",
    "ECG Reports",
    "Pathology Reports",
    "Doctor Prescriptions",
    "Discharge Summaries",
    "Consultation Reports",
    "Other Medical Documents",
]

VisibilityStatus = Literal["draft", "published", "archived"]
VerificationStatus = Literal["pending_review", "verified", "rejected"]


class MedicalDocumentResponse(BaseModel):
    document_id: str
    patient_id: str
    title: str
    category: DocumentCategory
    hospital_lab_name: str | None = None
    report_date: str
    uploaded_by: str
    uploaded_by_name: str | None = None
    uploaded_at: datetime
    mime_type: str
    file_size: int
    original_filename: str
    clinical_notes: str | None = None
    visibility_status: VisibilityStatus
    verification_status: VerificationStatus
    published_by: str | None = None
    published_at: datetime | None = None
    archived_by: str | None = None
    archived_at: datetime | None = None
    updated_at: datetime


class MedicalDocumentNotificationResponse(BaseModel):
    notification_id: str
    patient_id: str
    message: str
    link: str
    is_read: bool = False
    created_at: datetime
