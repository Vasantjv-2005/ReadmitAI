"""MongoDB repository for Cal.com-backed ReadmitAI appointments."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError

from app.core.database import database

APPOINTMENTS_COL = "appointments"
APPOINTMENT_WEBHOOKS_COL = "appointment_webhook_events"


def ensure_appointment_indexes() -> None:
    col = database[APPOINTMENTS_COL]
    col.create_index([("appointment_id", ASCENDING)], unique=True, name="uniq_appointment_id")
    col.create_index([("booking_token", ASCENDING)], unique=True, name="uniq_booking_token")
    col.create_index(
        [("calcom_booking_uid", ASCENDING)],
        unique=True,
        partialFilterExpression={"calcom_booking_uid": {"$type": "string"}},
        name="uniq_calcom_booking_uid",
    )
    col.create_index([("patient_id", ASCENDING), ("created_at", DESCENDING)], name="idx_apt_patient_created")
    col.create_index([("status", ASCENDING), ("scheduled_start", ASCENDING)], name="idx_apt_status_start")

    wh = database[APPOINTMENT_WEBHOOKS_COL]
    wh.create_index([("event_key", ASCENDING)], unique=True, name="uniq_calcom_webhook_event_key")


def insert_appointment_doc(data: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    doc = {
        **data,
        "appointment_id": f"APT-{uuid4().hex[:10].upper()}",
        "booking_token": f"rmt_{uuid4().hex[:16]}",
        "created_at": now,
        "updated_at": now,
    }
    database[APPOINTMENTS_COL].insert_one(doc)
    doc.pop("_id", None)
    return doc


def get_appointment_by_id(appointment_id: str) -> dict[str, Any] | None:
    return database[APPOINTMENTS_COL].find_one({"appointment_id": appointment_id}, {"_id": 0})


def get_appointment_by_calcom_uid(calcom_uid: str) -> dict[str, Any] | None:
    return database[APPOINTMENTS_COL].find_one({"calcom_booking_uid": calcom_uid}, {"_id": 0})


def get_appointment_by_booking_token(token: str) -> dict[str, Any] | None:
    return database[APPOINTMENTS_COL].find_one({"booking_token": token}, {"_id": 0})


def list_appointments(
    patient_id: str | None = None,
    status: str | None = None,
    appointment_type: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {}
    if patient_id:
        query["patient_id"] = patient_id.strip()
    if status:
        query["status"] = status.strip()
    if appointment_type:
        query["appointment_type"] = appointment_type.strip()
    return list(database[APPOINTMENTS_COL].find(query, {"_id": 0}).sort("created_at", DESCENDING).limit(limit))


def update_appointment_doc(appointment_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    clean = {k: v for k, v in updates.items() if v is not None}
    clean["updated_at"] = datetime.now(timezone.utc)
    return database[APPOINTMENTS_COL].find_one_and_update(
        {"appointment_id": appointment_id},
        {"$set": clean},
        projection={"_id": 0},
        return_document=True,
    )


def record_calcom_webhook_once(event_key: str, trigger_event: str) -> bool:
    try:
        database[APPOINTMENT_WEBHOOKS_COL].insert_one({
            "event_key": event_key,
            "trigger_event": trigger_event,
            "received_at": datetime.now(timezone.utc),
        })
        return True
    except DuplicateKeyError:
        return False
