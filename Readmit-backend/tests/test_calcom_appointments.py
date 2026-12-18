"""Tests for Cal.com appointment initiation, privacy, webhook verification, and sync."""
from __future__ import annotations

import hashlib
import hmac
import json
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.core.database import database
from app.core.security import reset_security_state
from app.repositories.appointment_repository import (
    APPOINTMENTS_COL,
    APPOINTMENT_WEBHOOKS_COL,
    ensure_appointment_indexes,
)
from app.repositories.patient_repository import create_patient_record
from app.repositories.user_repository import delete_user
from app.schemas.appointment import AppointmentInitiateRequest, AppointmentUpdateRequest
from app.schemas.auth import UserCreateRequest
from app.services.appointment_service import (
    initiate_appointment_service,
    list_appointments_service,
    process_calcom_webhook_service,
    sync_calcom_bookings_service,
    update_appointment_service,
)
from app.services.auth_service import create_staff_account


def test_calcom_appointment_booking_privacy_webhook_and_sync(monkeypatch):
    ensure_appointment_indexes()
    ensure_appointment_indexes()
    reset_security_state()

    suffix = uuid4().hex[:6].upper()
    pt_id = f"SYN-APT-{suffix}"
    pt_name = f"Privacy Check {suffix}"
    clin = create_staff_account(
        UserCreateRequest(
            name="Apt Clinician",
            email=f"apt_clin_{suffix.lower()}@clinic.org",
            password="AptPassword!2026",
            role="clinician",
            hospital_name="Apt Clinic",
        ),
        actor_id="pytest_apt",
    )

    created_apt_id = None
    created_wh_keys: list[str] = []
    try:
        create_patient_record({
            "patient_id": pt_id,
            "patient_name": pt_name,
            "disease_type": "Heart Failure",
            "discharge_date": "2026-12-15",
            "age": 66,
            "sex": "female",
            "payer": "Medicare",
            "prior_admissions_12m": 2,
            "ed_visits_12m": 1,
            "chronic_condition_count": 3,
            "length_of_stay_days": 5,
            "medication_count": 6,
            "discharge_disposition": "home",
            "follow_up_scheduled": 0,
            "readmitted_30d": 0,
            "synthetic_record": True,
        })

        # 1. Nonexistent patient rejected
        with pytest.raises(HTTPException) as not_found:
            initiate_appointment_service(
                AppointmentInitiateRequest(patient_id="NONEXISTENT-999"),
                actor_id=clin.id,
            )
        assert not_found.value.status_code == 404

        # 2. Initiate creates pending_booking with ZERO PHI in URLs
        init_res = initiate_appointment_service(
            AppointmentInitiateRequest(
                patient_id=pt_id,
                appointment_type="medication_review",
                source_module="patient_360",
            ),
            actor_id=clin.id,
        )
        created_apt_id = init_res.appointment_id
        assert init_res.status == "pending_booking"
        assert pt_name not in init_res.embed_url
        assert pt_id not in init_res.embed_url
        assert "Heart" not in init_res.embed_url
        assert "cal.com/vasant-jevengekarwork-oe5n4x/readmit-ai" in init_res.embed_url

        # 3. Invalid webhook signature rejected (401)
        monkeypatch.setattr(settings, "calcom_webhook_secret", "test_cal_wh_secret")
        uid = f"cal_uid_{suffix}"
        wh_payload = {
            "triggerEvent": "BOOKING_CREATED",
            "createdAt": "2026-12-17T18:00:00Z",
            "payload": {
                "uid": uid,
                "startTime": "2026-12-18T10:00:00Z",
                "endTime": "2026-12-18T10:30:00Z",
                "metadata": {"booking_token": init_res.booking_token},
            },
        }
        raw_body = json.dumps(wh_payload).encode("utf-8")
        with pytest.raises(HTTPException) as bad_sig:
            process_calcom_webhook_service(raw_body, "bad_sig")
        assert bad_sig.value.status_code == 401

        # 4. Valid HMAC-SHA256 signature confirms booking -> scheduled & idempotent
        sig = hmac.new(b"test_cal_wh_secret", raw_body, hashlib.sha256).hexdigest()
        res1 = process_calcom_webhook_service(raw_body, sig)
        res2 = process_calcom_webhook_service(raw_body, sig)
        created_wh_keys.append(f"BOOKING_CREATED:{uid}:2026-12-17T18:00:00Z")
        assert res1["status"] == "processed"
        assert res2["status"] == "duplicate_ignored"

        apts = list_appointments_service(patient_id=pt_id)
        assert len(apts) == 1
        assert apts[0].status == "scheduled"
        assert apts[0].calcom_booking_uid == uid
        assert apts[0].scheduled_start is not None

        # 5. Staff can mark completed
        upd = update_appointment_service(
            created_apt_id,
            AppointmentUpdateRequest(status="completed"),
            actor_id=clin.id,
        )
        assert upd.status == "completed"

        # 6. Sync without CALCOM_API_KEY returns 503 (never simulates success)
        monkeypatch.setattr(settings, "calcom_api_key", "")
        with pytest.raises(HTTPException) as no_key:
            sync_calcom_bookings_service(actor_id=clin.id)
        assert no_key.value.status_code == 503
    finally:
        if created_apt_id:
            database[APPOINTMENTS_COL].delete_one({"appointment_id": created_apt_id})
        for k in created_wh_keys:
            database[APPOINTMENT_WEBHOOKS_COL].delete_one({"event_key": k})
        database["patient_records"].delete_one({"patient_id": pt_id})
        delete_user(clin.id)
        reset_security_state()
