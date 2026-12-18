"""Service layer for staff-uploaded medical reports and patient self-service access."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status

from app.core.database import database
from app.repositories.audit_repository import log_audit_event
from app.repositories.care_gap_repository import NOTIFICATIONS_COLLECTION, create_notification_dedup
from app.repositories.medical_document_repository import (
    MEDICAL_DOCUMENTS_COL,
    ensure_medical_document_indexes,
    get_medical_document_by_id,
    insert_medical_document,
    list_medical_documents_for_patient,
    update_medical_document,
)
from app.repositories.patient_repository import get_patient_record
from app.schemas.auth import UserResponse
from app.schemas.medical_document import (
    DocumentCategory,
    MedicalDocumentNotificationResponse,
    MedicalDocumentResponse,
    VerificationStatus,
    VisibilityStatus,
)

PRIVATE_STORAGE_DIR = Path(__file__).resolve().parents[2] / "storage" / "medical_documents"
MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB

ALLOWED_MIME_BY_EXT: dict[str, str] = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}

STAFF_DOC_ROLES = {"admin", "clinician", "care_team", "nurse"}


def _validate_file_content(filename: str, content_type: str | None, data: bytes) -> tuple[str, str]:
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File exceeds 10 MB limit.")

    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_MIME_BY_EXT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF, JPG, JPEG, and PNG files are allowed.",
        )

    expected_mime = ALLOWED_MIME_BY_EXT[ext]
    if content_type and content_type.lower() not in {expected_mime, "application/octet-stream", "image/jpg"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported MIME type '{content_type}' for {ext} file.",
        )

    # Magic-byte verification to prevent spoofed file extensions
    if ext == ".pdf" and not data.startswith(b"%PDF-"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid PDF file signature.")
    if ext in {".jpg", ".jpeg"} and not data.startswith(b"\xff\xd8\xff"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JPEG file signature.")
    if ext == ".png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid PNG file signature.")

    return ext, expected_mime


def _emit_patient_report_notification(patient_id: str, document_id: str) -> None:
    """Create non-PHI in-app notification in care_notifications when a report is published."""
    patient_users = list(database["users"].find({"role": "patient", "patient_id": patient_id, "is_active": True}, {"_id": 1}))
    recipient_ids = [str(u["_id"]) for u in patient_users] or [f"patient:{patient_id}"]

    for rid in recipient_ids:
        create_notification_dedup(
            recipient_user_id=rid,
            category="medical_report_published",
            message="A new medical report is available in your account.",
            dedup_key=f"medical_report_published:{document_id}",
            patient_id=patient_id,
        )


def upload_medical_document_service(
    *,
    patient_id: str,
    title: str,
    category: DocumentCategory,
    hospital_lab_name: str | None,
    report_date: str,
    clinical_notes: str | None,
    visibility_status: VisibilityStatus,
    verification_status: VerificationStatus,
    filename: str,
    content_type: str | None,
    file_bytes: bytes,
    actor: UserResponse,
) -> MedicalDocumentResponse:
    ensure_medical_document_indexes()
    pid = patient_id.strip()
    if get_patient_record(pid) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Patient '{pid}' not found.")

    ext, mime_type = _validate_file_content(filename, content_type, file_bytes)
    PRIVATE_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    storage_name = f"meddoc_{uuid4().hex}{ext}"
    storage_path = PRIVATE_STORAGE_DIR / storage_name
    storage_path.write_bytes(file_bytes)

    now = datetime.now(timezone.utc)
    doc_payload: dict[str, Any] = {
        "patient_id": pid,
        "title": title.strip(),
        "category": category,
        "hospital_lab_name": (hospital_lab_name or "").strip() or None,
        "report_date": report_date.strip(),
        "uploaded_by": actor.id,
        "uploaded_by_name": actor.name,
        "storage_reference": storage_name,
        "original_filename": Path(filename or f"report{ext}").name,
        "mime_type": mime_type,
        "file_size": len(file_bytes),
        "clinical_notes": (clinical_notes or "").strip() or None,
        "visibility_status": visibility_status,
        "verification_status": verification_status,
        "published_by": actor.id if visibility_status == "published" else None,
        "published_at": now if visibility_status == "published" else None,
        "archived_by": None,
        "archived_at": None,
    }
    saved = insert_medical_document(doc_payload)

    log_audit_event(
        event_type="medical_document_uploaded",
        resource_type=MEDICAL_DOCUMENTS_COL,
        resource_id=saved["document_id"],
        status="success",
        metadata={"actor_id": actor.id, "patient_id": pid, "visibility_status": visibility_status},
    )

    if visibility_status == "published":
        log_audit_event(
            event_type="medical_document_published",
            resource_type=MEDICAL_DOCUMENTS_COL,
            resource_id=saved["document_id"],
            status="success",
            metadata={"actor_id": actor.id, "patient_id": pid},
        )
        _emit_patient_report_notification(pid, saved["document_id"])

    return MedicalDocumentResponse(**saved)


def list_staff_patient_documents_service(patient_id: str) -> list[MedicalDocumentResponse]:
    ensure_medical_document_indexes()
    docs = list_medical_documents_for_patient(patient_id=patient_id.strip())
    return [MedicalDocumentResponse(**d) for d in docs]


def publish_medical_document_service(document_id: str, actor: UserResponse) -> MedicalDocumentResponse:
    existing = get_medical_document_by_id(document_id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medical document not found.")
    if existing.get("visibility_status") == "archived":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Archived reports cannot be published.")

    now = datetime.now(timezone.utc)
    updated = update_medical_document(
        document_id,
        {
            "visibility_status": "published",
            "published_by": actor.id,
            "published_at": now,
        },
    )
    assert updated is not None
    log_audit_event(
        event_type="medical_document_published",
        resource_type=MEDICAL_DOCUMENTS_COL,
        resource_id=document_id,
        status="success",
        metadata={"actor_id": actor.id, "patient_id": updated["patient_id"]},
    )
    _emit_patient_report_notification(updated["patient_id"], document_id)
    return MedicalDocumentResponse(**updated)


def archive_medical_document_service(document_id: str, actor: UserResponse) -> MedicalDocumentResponse:
    existing = get_medical_document_by_id(document_id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medical document not found.")
    now = datetime.now(timezone.utc)
    updated = update_medical_document(
        document_id,
        {
            "visibility_status": "archived",
            "archived_by": actor.id,
            "archived_at": now,
        },
    )
    assert updated is not None
    log_audit_event(
        event_type="medical_document_archived",
        resource_type=MEDICAL_DOCUMENTS_COL,
        resource_id=document_id,
        status="success",
        metadata={"actor_id": actor.id, "patient_id": updated["patient_id"]},
    )
    return MedicalDocumentResponse(**updated)


def list_my_medical_reports_service(
    current_user: UserResponse,
    q: str | None = None,
    category: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[MedicalDocumentResponse]:
    if not current_user.patient_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No verified patient ID is linked to this account.",
        )
    docs = list_medical_documents_for_patient(
        patient_id=current_user.patient_id,
        visibility_status="published",
        category=category,
        q=q,
        start_date=start_date,
        end_date=end_date,
    )
    return [MedicalDocumentResponse(**d) for d in docs]


def list_my_report_notifications_service(current_user: UserResponse) -> list[MedicalDocumentNotificationResponse]:
    if not current_user.patient_id:
        return []
    docs = list(
        database[NOTIFICATIONS_COLLECTION]
        .find(
            {
                "category": "medical_report_published",
                "patient_id": current_user.patient_id,
            },
            {"_id": 0},
        )
        .sort("created_at", -1)
        .limit(30)
    )
    return [
        MedicalDocumentNotificationResponse(
            notification_id=d["notification_id"],
            patient_id=d["patient_id"],
            message=d["message"],
            link=d.get("link") or "/my-reports",
            is_read=bool(d.get("is_read", False)),
            created_at=d["created_at"],
        )
        for d in docs
    ]


def get_authorized_document_file_service(
    document_id: str,
    current_user: UserResponse,
    disposition: str = "attachment",
) -> tuple[Path, dict[str, Any]]:
    doc = get_medical_document_by_id(document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medical document not found.")

    if current_user.role == "patient":
        if not current_user.patient_id or doc["patient_id"] != current_user.patient_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to access this report.")
        if doc.get("visibility_status") != "published":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Report is not published for patient access.")
    elif current_user.role not in STAFF_DOC_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions.")

    file_path = (PRIVATE_STORAGE_DIR / doc["storage_reference"]).resolve()
    if not str(file_path).startswith(str(PRIVATE_STORAGE_DIR.resolve())) or not file_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored document file not found.")

    event_name = "medical_document_viewed" if disposition == "inline" else "medical_document_downloaded"
    log_audit_event(
        event_type=event_name,
        resource_type=MEDICAL_DOCUMENTS_COL,
        resource_id=document_id,
        status="success",
        metadata={"actor_id": current_user.id, "role": current_user.role, "patient_id": doc["patient_id"]},
    )
    return file_path, doc
