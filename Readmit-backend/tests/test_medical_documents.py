"""Tests for Staff-Uploaded Medical Reports & Patient Access workflow."""
from __future__ import annotations

import asyncio
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import HTTPException, UploadFile
from starlette.datastructures import Headers

from app.api.deps import require_roles
from app.api.routes.medical_documents import (
    download_medical_document_endpoint as download_medical_document,
    list_my_medical_reports_endpoint as list_my_medical_reports,
    list_my_report_notifications_endpoint as list_my_report_notifications,
    list_staff_patient_documents_endpoint as list_patient_medical_documents,
    publish_medical_document_endpoint as publish_medical_document,
    upload_medical_document_endpoint as upload_medical_document,
)
from app.core.database import database
from app.core.security import reset_security_state
from app.repositories.care_gap_repository import NOTIFICATIONS_COLLECTION
from app.repositories.medical_document_repository import (
    MEDICAL_DOCUMENTS_COL as MEDICAL_DOCUMENTS_COLLECTION,
    ensure_medical_document_indexes,
)
from app.repositories.patient_repository import create_patient_record
from app.repositories.user_repository import delete_user
from app.schemas.auth import UserCreateRequest
from app.services.auth_service import authenticate_patient_by_id, create_staff_account


def _make_upload(filename: str, content: bytes, content_type: str) -> UploadFile:
    return UploadFile(
        file=BytesIO(content),
        filename=filename,
        headers=Headers({"content-type": content_type}),
    )


def test_medical_documents_end_to_end_rbac_idor_and_audit():
    ensure_medical_document_indexes()
    ensure_medical_document_indexes()
    reset_security_state()

    suffix = uuid4().hex[:6].upper()
    pt_a_id = f"SYN-DOC-A-{suffix}"
    pt_b_id = f"SYN-DOC-B-{suffix}"
    nurse_email = f"nurse_{suffix.lower()}@clinic.org"
    clin_email = f"clin_{suffix.lower()}@clinic.org"
    pharm_email = f"pharm_{suffix.lower()}@clinic.org"
    pt_a_email = f"pta_{suffix.lower()}@example.com"
    pt_b_email = f"ptb_{suffix.lower()}@example.com"
    pw = "DocTestPass!2026"

    nurse = clin = pharm = pt_a_user = pt_b_user = None
    created_doc_ids: list[str] = []

    try:
        create_patient_record(
            {
                "patient_id": pt_a_id,
                "patient_name": f"Patient A {suffix}",
                "age": 54,
                "sex": "female",
                "payer": "Medicare",
                "discharge_date": "2026-12-10",
                "discharge_disposition": "home",
                "length_of_stay_days": 4,
                "prior_admissions_12m": 1,
                "ed_visits_12m": 0,
                "chronic_condition_count": 2,
                "medication_count": 4,
                "follow_up_scheduled": 1,
                "status": "discharged",
            }
        )
        create_patient_record(
            {
                "patient_id": pt_b_id,
                "patient_name": f"Patient B {suffix}",
                "age": 61,
                "sex": "male",
                "payer": "Private",
                "discharge_date": "2026-12-11",
                "discharge_disposition": "home",
                "length_of_stay_days": 3,
                "prior_admissions_12m": 0,
                "ed_visits_12m": 0,
                "chronic_condition_count": 1,
                "medication_count": 2,
                "follow_up_scheduled": 1,
                "status": "discharged",
            }
        )

        nurse = create_staff_account(
            UserCreateRequest(name="Nurse Joy", email=nurse_email, password=pw, role="nurse"),
            actor_id="pytest_med_doc",
        )
        clin = create_staff_account(
            UserCreateRequest(
                name="Dr. Clinician",
                email=clin_email,
                password=pw,
                role="clinician",
                hospital_name="Test Clinic",
            ),
            actor_id="pytest_med_doc",
        )
        pharm = create_staff_account(
            UserCreateRequest(name="Pharm Bob", email=pharm_email, password=pw, role="pharmacist"),
            actor_id="pytest_med_doc",
        )
        pt_a_user = create_staff_account(
            UserCreateRequest(
                name=f"Patient A {suffix}",
                email=pt_a_email,
                password=pw,
                role="patient",
                patient_id=pt_a_id,
            ),
            actor_id="pytest_med_doc",
        )
        pt_b_user = create_staff_account(
            UserCreateRequest(
                name=f"Patient B {suffix}",
                email=pt_b_email,
                password=pw,
                role="patient",
                patient_id=pt_b_id,
            ),
            actor_id="pytest_med_doc",
        )

        pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"
        png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 16

        # 1. Invalid/spoofed file upload rejected (400)
        with pytest.raises(HTTPException) as bad_exc:
            asyncio.run(
                upload_medical_document(
                    patient_id=pt_a_id,
                    title="Spoofed Report",
                    category="Blood Test Reports",
                    hospital_lab_name="City Lab",
                    report_date="2026-12-12",
                    clinical_notes=None,
                    visibility_status="draft",
                    verification_status="pending_review",
                    file=_make_upload("malware.pdf", b"NOT_A_REAL_PDF_HEADER", "application/pdf"),
                    current_user=nurse,
                )
            )
        assert bad_exc.value.status_code == 400

        # 2. Nurse uploads a Draft Blood Test PDF for Patient A
        doc_a = asyncio.run(
            upload_medical_document(
                patient_id=pt_a_id,
                title=f"CBC Blood Panel {suffix}",
                category="Blood Test Reports",
                hospital_lab_name="City Diagnostics Lab",
                report_date="2026-12-12",
                clinical_notes="Hemoglobin stable",
                visibility_status="draft",
                verification_status="verified",
                file=_make_upload("cbc_panel.pdf", pdf_bytes, "application/pdf"),
                current_user=nurse,
            )
        )
        doc_a_id = doc_a.document_id
        created_doc_ids.append(doc_a_id)
        assert doc_a.patient_id == pt_a_id
        assert doc_a.visibility_status == "draft"

        # 3. Clinician uploads a Published PNG X-Ray for Patient A
        doc_png = asyncio.run(
            upload_medical_document(
                patient_id=pt_a_id,
                title=f"Chest X-Ray {suffix}",
                category="X-Ray Reports",
                hospital_lab_name="Metro Imaging",
                report_date="2026-12-13",
                clinical_notes=None,
                visibility_status="published",
                verification_status="verified",
                file=_make_upload("chest_xray.png", png_bytes, "image/png"),
                current_user=clin,
            )
        )
        doc_png_id = doc_png.document_id
        created_doc_ids.append(doc_png_id)

        # 4. Pharmacist is denied upload, staff list, and download (403)
        staff_guard = require_roles("admin", "clinician", "care_team", "nurse")
        with pytest.raises(HTTPException) as pharm_guard_exc:
            staff_guard(current_user=pharm)
        assert pharm_guard_exc.value.status_code == 403

        with pytest.raises(HTTPException) as pharm_dl_exc:
            download_medical_document(
                document_id=doc_png_id,
                disposition="attachment",
                current_user=pharm,
            )
        assert pharm_dl_exc.value.status_code == 403

        # 5. Patient A sees only published PNG, NOT the draft PDF
        my_before = list_my_medical_reports(q=None, category=None, start_date=None, end_date=None, current_user=pt_a_user)
        my_ids_before = [item.document_id for item in my_before]
        assert doc_png_id in my_ids_before
        assert doc_a_id not in my_ids_before

        with pytest.raises(HTTPException) as draft_dl_exc:
            download_medical_document(
                document_id=doc_a_id,
                disposition="attachment",
                current_user=pt_a_user,
            )
        assert draft_dl_exc.value.status_code == 403

        # 6. Nurse explicitly publishes the draft PDF -> notification created
        pub_res = publish_medical_document(document_id=doc_a_id, current_user=nurse)
        assert pub_res.visibility_status == "published"
        assert pub_res.published_by == nurse.id

        # 7. Patient A now sees both reports, gets non-PHI notification, and downloads exact PDF bytes
        my_after = list_my_medical_reports(q=None, category=None, start_date=None, end_date=None, current_user=pt_a_user)
        my_ids_after = [item.document_id for item in my_after]
        assert doc_a_id in my_ids_after

        notifs = list_my_report_notifications(current_user=pt_a_user)
        assert any(
            n.message == "A new medical report is available in your account."
            and "CBC" not in n.message
            and "Hemoglobin" not in n.message
            for n in notifs
        )

        preview_resp = download_medical_document(
            document_id=doc_a_id,
            disposition="inline",
            current_user=pt_a_user,
        )
        assert Path(preview_resp.path).read_bytes() == pdf_bytes

        dl_resp = download_medical_document(
            document_id=doc_a_id,
            disposition="attachment",
            current_user=pt_a_user,
        )
        assert Path(dl_resp.path).read_bytes() == pdf_bytes

        # 8. IDOR: Patient B cannot see or download Patient A's published report
        b_list = list_my_medical_reports(q=None, category=None, start_date=None, end_date=None, current_user=pt_b_user)
        assert b_list == []

        with pytest.raises(HTTPException) as idor_exc:
            download_medical_document(
                document_id=doc_a_id,
                disposition="attachment",
                current_user=pt_b_user,
            )
        assert idor_exc.value.status_code == 403

        # 9. Staff list returns both documents for Patient A
        staff_list = list_patient_medical_documents(patient_id=pt_a_id, _=nurse)
        assert len(staff_list) == 2

        # 10. Patient ID-only login works for both linked and auto-provisioned patients
        token_res = authenticate_patient_by_id(pt_a_id.lower())
        assert token_res.user.role == "patient"
        assert token_res.user.patient_id == pt_a_id
        assert len(list_my_medical_reports(q=None, category=None, start_date=None, end_date=None, current_user=token_res.user)) == 2

        with pytest.raises(HTTPException) as unknown_pid_exc:
            authenticate_patient_by_id(f"SYN-NOPE-{suffix}")
        assert unknown_pid_exc.value.status_code == 404

        # 11. Verify audit events recorded
        audits = list(
            database["audit_events"].find(
                {"resource_id": {"$in": created_doc_ids}},
                {"_id": 0, "event_type": 1},
            )
        )
        event_types = {a["event_type"] for a in audits}
        assert "medical_document_uploaded" in event_types
        assert "medical_document_published" in event_types
        assert "medical_document_viewed" in event_types
        assert "medical_document_downloaded" in event_types

    finally:
        for doc_id in created_doc_ids:
            doc = database[MEDICAL_DOCUMENTS_COLLECTION].find_one({"document_id": doc_id})
            if doc and doc.get("storage_reference"):
                p = Path(__file__).resolve().parents[1] / doc["storage_reference"]
                if p.exists():
                    p.unlink(missing_ok=True)
        if created_doc_ids:
            database[MEDICAL_DOCUMENTS_COLLECTION].delete_many({"document_id": {"$in": created_doc_ids}})
            database["audit_events"].delete_many({"resource_id": {"$in": created_doc_ids}})
        database[NOTIFICATIONS_COLLECTION].delete_many({"patient_id": {"$in": [pt_a_id, pt_b_id]}})
        database["patient_records"].delete_many({"patient_id": {"$in": [pt_a_id, pt_b_id]}})
        for u in (nurse, clin, pharm, pt_a_user, pt_b_user):
            if u is not None:
                delete_user(u.id)
