"""Service layer for Cal.com appointment booking, webhook verification, and API sync."""
from __future__ import annotations

import hashlib
import hmac
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from fastapi import HTTPException, status

from app.core.config import settings
from app.core.database import database
from app.repositories.appointment_repository import (
    APPOINTMENTS_COL,
    ensure_appointment_indexes,
    get_appointment_by_booking_token,
    get_appointment_by_calcom_uid,
    get_appointment_by_id,
    insert_appointment_doc,
    list_appointments,
    record_calcom_webhook_once,
    update_appointment_doc,
)
from app.repositories.audit_repository import log_audit_event
from app.schemas.appointment import (
    AppointmentInitiateRequest,
    AppointmentInitiateResponse,
    AppointmentResponse,
    AppointmentUpdateRequest,
)


def _clean_calcom_urls() -> tuple[str, str]:
    """Return (embed_url, fallback_url) containing ZERO PHI or patient details."""
    base = settings.calcom_booking_url.strip()
    parsed = urlparse(base)
    params = dict(parse_qsl(parsed.query))
    fallback_url = urlunparse(parsed._replace(query=urlencode(params)))
    embed_params = {**params, "embed": "true"}
    embed_url = urlunparse(parsed._replace(query=urlencode(embed_params)))
    return embed_url, fallback_url


def _resolve_patient_display(patient_id: str) -> str:
    pt = database["patient_records"].find_one({"patient_id": patient_id}, {"patient_name": 1, "_id": 0})
    if pt and pt.get("patient_name"):
        return f"{pt['patient_name']} ({patient_id})"
    h3 = database["competition_h3_prioritization"].find_one(
        {"$or": [{"encounter_id": patient_id}, {"patient_id": patient_id}]},
        {"patient_name": 1, "patient_id": 1, "_id": 0},
    )
    if h3 and h3.get("patient_name"):
        return f"{h3['patient_name']} ({patient_id})"
    return patient_id


def _patient_exists_in_readmit(patient_id: str) -> bool:
    pid = patient_id.strip()
    if database["patient_records"].find_one({"patient_id": pid}, {"_id": 1}):
        return True
    if database["prediction_results"].find_one({"patient_id": pid}, {"_id": 1}):
        return True
    if database["interventions"].find_one({"patient_id": pid}, {"_id": 1}):
        return True
    if database["competition_h3_predictions"].find_one({"$or": [{"encounter_id": pid}, {"patient_id": pid}]}, {"_id": 1}):
        return True
    if database["competition_h3_prioritization"].find_one({"$or": [{"encounter_id": pid}, {"patient_id": pid}]}, {"_id": 1}):
        return True
    return False


def initiate_appointment_service(
    payload: AppointmentInitiateRequest,
    actor_id: str,
) -> AppointmentInitiateResponse:
    ensure_appointment_indexes()
    pid = payload.patient_id.strip()
    if not _patient_exists_in_readmit(pid):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{pid}' not found in ReadmitAI.",
        )

    embed_url, fallback_url = _clean_calcom_urls()
    doc = insert_appointment_doc({
        "patient_id": pid,
        "appointment_type": payload.appointment_type,
        "status": "pending_booking",
        "calcom_booking_uid": None,
        "scheduled_start": None,
        "scheduled_end": None,
        "source_module": payload.source_module,
        "created_by": actor_id,
        "notes": payload.notes,
    })

    log_audit_event(
        event_type="appointment_booking_initiated",
        resource_type=APPOINTMENTS_COL,
        resource_id=doc["appointment_id"],
        status="success",
        metadata={"actor_id": actor_id, "source_module": payload.source_module, "appointment_type": payload.appointment_type},
    )

    return AppointmentInitiateResponse(
        appointment_id=doc["appointment_id"],
        patient_id=pid,
        appointment_type=doc["appointment_type"],
        status="pending_booking",
        booking_token=doc["booking_token"],
        embed_url=embed_url,
        fallback_url=fallback_url,
        message=(
            "Complete the booking in Cal.com. Appointment remains 'pending_booking' "
            "until confirmed via Cal.com webhook or API sync."
        ),
    )


def list_appointments_service(
    patient_id: str | None = None,
    status_filter: str | None = None,
    appointment_type: str | None = None,
) -> list[AppointmentResponse]:
    ensure_appointment_indexes()
    docs = list_appointments(patient_id=patient_id, status=status_filter, appointment_type=appointment_type)
    out: list[AppointmentResponse] = []
    for d in docs:
        d["patient_display"] = _resolve_patient_display(d["patient_id"])
        out.append(AppointmentResponse(**d))
    return out


def update_appointment_service(
    appointment_id: str,
    payload: AppointmentUpdateRequest,
    actor_id: str,
) -> AppointmentResponse:
    existing = get_appointment_by_id(appointment_id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")

    updates = payload.model_dump(exclude_unset=True)
    updated = update_appointment_doc(appointment_id, updates)
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")

    log_audit_event(
        event_type="appointment_updated",
        resource_type=APPOINTMENTS_COL,
        resource_id=appointment_id,
        status="success",
        metadata={"actor_id": actor_id, "status": updated.get("status")},
    )
    updated["patient_display"] = _resolve_patient_display(updated["patient_id"])
    return AppointmentResponse(**updated)


def verify_calcom_webhook_signature(raw_body: bytes, signature_header: str) -> bool:
    secret = settings.calcom_webhook_secret.strip()
    if not secret or not signature_header:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip().lower())


def _parse_iso_dt(val: Any) -> datetime | None:
    if not val:
        return None
    s = str(val).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _extract_booking_token(payload: dict[str, Any]) -> str | None:
    meta = payload.get("metadata") or {}
    if isinstance(meta, dict) and meta.get("booking_token"):
        return str(meta["booking_token"]).strip()
    responses = payload.get("responses") or {}
    if isinstance(responses, dict):
        for v in responses.values():
            val = v.get("value") if isinstance(v, dict) else v
            if isinstance(val, str) and val.startswith("rmt_"):
                return val.strip()
    return None


def process_calcom_webhook_service(raw_body: bytes, signature_header: str) -> dict[str, Any]:
    if not verify_calcom_webhook_signature(raw_body, signature_header):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Cal.com webhook signature.",
        )

    event_data = json.loads(raw_body.decode("utf-8"))
    trigger_event = str(event_data.get("triggerEvent") or "").upper()
    payload = event_data.get("payload") or {}
    uid = str(payload.get("uid") or payload.get("bookingId") or "")
    created_at = str(event_data.get("createdAt") or "")
    event_key = f"{trigger_event}:{uid}:{created_at}"

    if not record_calcom_webhook_once(event_key, trigger_event):
        return {"status": "duplicate_ignored", "trigger_event": trigger_event}

    apt = get_appointment_by_calcom_uid(uid) if uid else None
    if apt is None:
        token = _extract_booking_token(payload)
        if token:
            apt = get_appointment_by_booking_token(token)

    if apt is None:
        return {"status": "unmatched_booking", "trigger_event": trigger_event, "uid": uid}

    status_map = {
        "BOOKING_CREATED": "scheduled",
        "BOOKING_CONFIRMED": "scheduled",
        "BOOKING_RESCHEDULED": "rescheduled",
        "BOOKING_CANCELLED": "cancelled",
        "MEETING_ENDED": "completed",
    }
    new_status = status_map.get(trigger_event)
    if not new_status:
        return {"status": "ignored_event", "trigger_event": trigger_event}

    updates: dict[str, Any] = {
        "status": new_status,
        "calcom_booking_uid": uid or apt.get("calcom_booking_uid"),
    }
    start_dt = _parse_iso_dt(payload.get("startTime"))
    end_dt = _parse_iso_dt(payload.get("endTime"))
    if start_dt:
        updates["scheduled_start"] = start_dt
    if end_dt:
        updates["scheduled_end"] = end_dt

    update_appointment_doc(apt["appointment_id"], updates)
    log_audit_event(
        event_type=f"appointment_calcom_{new_status}",
        resource_type=APPOINTMENTS_COL,
        resource_id=apt["appointment_id"],
        status="success",
        metadata={"trigger_event": trigger_event},
    )
    return {"status": "processed", "trigger_event": trigger_event, "appointment_id": apt["appointment_id"]}


def sync_calcom_bookings_service(actor_id: str) -> dict[str, Any]:
    api_key = settings.calcom_api_key.strip()
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "CALCOM_API_KEY is not configured in backend .env. "
                "Add CALCOM_API_KEY or configure the Cal.com webhook to sync bookings automatically."
            ),
        )

    url = f"{settings.calcom_api_base_url.rstrip('/')}/bookings"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "cal-api-version": "2024-08-13",
            "Accept": "application/json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Cal.com API error ({exc.code}).",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to reach Cal.com API.",
        ) from exc

    bookings = body.get("data") if isinstance(body, dict) else []
    if not isinstance(bookings, list):
        bookings = []

    updated_count = 0
    for b in bookings:
        uid = str(b.get("uid") or "")
        apt = get_appointment_by_calcom_uid(uid) if uid else None
        if apt is None:
            token = _extract_booking_token(b)
            if token:
                apt = get_appointment_by_booking_token(token)
        if apt is None:
            continue
        b_status = str(b.get("status") or "").lower()
        mapped = "cancelled" if "cancel" in b_status else "scheduled"
        update_appointment_doc(apt["appointment_id"], {
            "calcom_booking_uid": uid or apt.get("calcom_booking_uid"),
            "status": mapped,
            "scheduled_start": _parse_iso_dt(b.get("start") or b.get("startTime")),
            "scheduled_end": _parse_iso_dt(b.get("end") or b.get("endTime")),
        })
        updated_count += 1

    log_audit_event(
        event_type="appointments_calcom_synced",
        resource_type=APPOINTMENTS_COL,
        resource_id="calcom_api",
        status="success",
        metadata={"actor_id": actor_id, "updated_count": updated_count},
    )
    return {"fetched": len(bookings), "updated": updated_count}
