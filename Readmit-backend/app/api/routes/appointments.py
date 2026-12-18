"""FastAPI routes for Cal.com Appointments & Webhook Synchronization."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query, Request

from app.api.deps import require_roles
from app.schemas.appointment import (
    AppointmentInitiateRequest,
    AppointmentInitiateResponse,
    AppointmentResponse,
    AppointmentUpdateRequest,
)
from app.schemas.auth import UserResponse
from app.services.appointment_service import (
    initiate_appointment_service,
    list_appointments_service,
    process_calcom_webhook_service,
    sync_calcom_bookings_service,
    update_appointment_service,
)

router = APIRouter(prefix="/appointments", tags=["Appointments (Cal.com)"])


@router.post("/initiate", response_model=AppointmentInitiateResponse)
def initiate_appointment_endpoint(
    payload: AppointmentInitiateRequest,
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> AppointmentInitiateResponse:
    return initiate_appointment_service(payload, actor_id=current_user.id)


@router.get("", response_model=list[AppointmentResponse])
def list_appointments_endpoint(
    patient_id: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default=None, max_length=32),
    appointment_type: str | None = Query(default=None, max_length=40),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> list[AppointmentResponse]:
    return list_appointments_service(patient_id=patient_id, status_filter=status, appointment_type=appointment_type)


@router.patch("/{appointment_id}", response_model=AppointmentResponse)
def update_appointment_endpoint(
    appointment_id: str,
    payload: AppointmentUpdateRequest,
    current_user: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> AppointmentResponse:
    return update_appointment_service(appointment_id, payload, actor_id=current_user.id)


@router.post("/sync")
def sync_calcom_bookings_endpoint(
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> dict:
    return sync_calcom_bookings_service(actor_id=current_user.id)


@router.post("/webhook")
async def calcom_webhook_endpoint(
    request: Request,
    x_cal_signature_256: str = Header(default="", alias="X-Cal-Signature-256"),
) -> dict:
    raw_body = await request.body()
    return process_calcom_webhook_service(raw_body, x_cal_signature_256)
