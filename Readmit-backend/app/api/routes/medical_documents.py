"""Authenticated FastAPI routes for staff-uploaded medical reports and patient self-service access."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse

from app.api.deps import require_roles
from app.schemas.auth import UserResponse
from app.schemas.medical_document import (
    DocumentCategory,
    MedicalDocumentNotificationResponse,
    MedicalDocumentResponse,
    VerificationStatus,
    VisibilityStatus,
)
from app.services.medical_document_service import (
    archive_medical_document_service,
    get_authorized_document_file_service,
    list_my_medical_reports_service,
    list_my_report_notifications_service,
    list_staff_patient_documents_service,
    publish_medical_document_service,
    upload_medical_document_service,
)

router = APIRouter(prefix="/medical-documents", tags=["Medical Reports & Documents"])


@router.post("/upload", response_model=MedicalDocumentResponse, status_code=201)
async def upload_medical_document_endpoint(
    patient_id: str = Form(..., min_length=1, max_length=64),
    title: str = Form(..., min_length=2, max_length=160),
    category: DocumentCategory = Form(...),
    hospital_lab_name: str | None = Form(default=None, max_length=160),
    report_date: str = Form(..., min_length=8, max_length=20),
    clinical_notes: str | None = Form(default=None, max_length=500),
    visibility_status: VisibilityStatus = Form(default="draft"),
    verification_status: VerificationStatus = Form(default="pending_review"),
    file: UploadFile = File(...),
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "care_team", "nurse")),
) -> MedicalDocumentResponse:
    data = await file.read()
    return upload_medical_document_service(
        patient_id=patient_id,
        title=title,
        category=category,
        hospital_lab_name=hospital_lab_name,
        report_date=report_date,
        clinical_notes=clinical_notes,
        visibility_status=visibility_status,
        verification_status=verification_status,
        filename=file.filename or "report.pdf",
        content_type=file.content_type,
        file_bytes=data,
        actor=current_user,
    )


@router.get("/patient/{patient_id}", response_model=list[MedicalDocumentResponse])
def list_staff_patient_documents_endpoint(
    patient_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team", "nurse")),
) -> list[MedicalDocumentResponse]:
    return list_staff_patient_documents_service(patient_id)


@router.patch("/{document_id}/publish", response_model=MedicalDocumentResponse)
def publish_medical_document_endpoint(
    document_id: str,
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "care_team", "nurse")),
) -> MedicalDocumentResponse:
    return publish_medical_document_service(document_id, actor=current_user)


@router.patch("/{document_id}/archive", response_model=MedicalDocumentResponse)
def archive_medical_document_endpoint(
    document_id: str,
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "care_team", "nurse")),
) -> MedicalDocumentResponse:
    return archive_medical_document_service(document_id, actor=current_user)


@router.get("/my-reports", response_model=list[MedicalDocumentResponse])
def list_my_medical_reports_endpoint(
    q: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=60),
    start_date: str | None = Query(default=None, max_length=20),
    end_date: str | None = Query(default=None, max_length=20),
    current_user: UserResponse = Depends(require_roles("patient")),
) -> list[MedicalDocumentResponse]:
    return list_my_medical_reports_service(
        current_user=current_user,
        q=q,
        category=category,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/my-notifications", response_model=list[MedicalDocumentNotificationResponse])
def list_my_report_notifications_endpoint(
    current_user: UserResponse = Depends(require_roles("patient")),
) -> list[MedicalDocumentNotificationResponse]:
    return list_my_report_notifications_service(current_user)


@router.get("/{document_id}/download")
def download_medical_document_endpoint(
    document_id: str,
    disposition: str = Query(default="attachment", pattern="^(inline|attachment)$"),
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "care_team", "nurse", "patient")),
) -> FileResponse:
    file_path, doc = get_authorized_document_file_service(
        document_id=document_id,
        current_user=current_user,
        disposition=disposition,
    )
    return FileResponse(
        path=str(file_path),
        media_type=doc["mime_type"],
        filename=doc["original_filename"],
        content_disposition_type=disposition,
    )
