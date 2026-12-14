from datetime import date

from fastapi import HTTPException, status

from app.core.database import database
from app.repositories.audit_repository import log_audit_event
from app.repositories.patient_repository import (
    get_patient_record,
    update_patient_record,
)
from app.repositories.visit_repository import (
    count_visits_for_patient,
    get_dashboard_visit_counts,
    get_latest_visit_for_patient,
    get_visit_by_id,
    insert_visit_with_sequence,
    list_recent_visits,
    list_visits_for_patient,
)
from app.schemas.visit import (
    PatientVisitCountResponse,
    PatientVisitCreateRequest,
    PatientVisitListResponse,
    PatientVisitResponse,
    RecentVisitsResponse,
    VisitDashboardSummaryResponse,
    VisitPredictionSummary,
)
from app.services.prediction_service import MODEL_NAME, MODEL_VERSION


def _customer_type(total_visits: int) -> str:
    return "returning" if total_visits >= 2 else "new"


def _customer_label(total_visits: int) -> str:
    if total_visits <= 0:
        return "New Customer (No visits yet)"
    if total_visits == 1:
        return "New Customer · Visit #1"
    return f"Returning Customer · {total_visits} Visits"


def _predictions_by_visit_ids(visit_ids: list[str]) -> dict[str, list[VisitPredictionSummary]]:
    if not visit_ids:
        return {}
    grouped: dict[str, list[VisitPredictionSummary]] = {}
    cursor = (
        database["prediction_results"]
        .find({"visit_id": {"$in": visit_ids}})
        .sort("created_at", -1)
    )
    for doc in cursor:
        vid = doc.get("visit_id")
        if not vid:
            continue
        grouped.setdefault(vid, []).append(
            VisitPredictionSummary(
                id=str(doc["_id"]),
                probability=float(doc["probability"]),
                risk_tier=str(doc.get("risk_tier") or "normal"),
                model_name=str(doc.get("model_name") or MODEL_NAME),
                model_version=str(doc.get("model_version") or MODEL_VERSION),
                created_at=doc["created_at"],
            )
        )
    return grouped


def _to_visit_response(
    doc: dict,
    predictions: list[VisitPredictionSummary] | None = None,
    idempotent_replay: bool = False,
) -> PatientVisitResponse:
    return PatientVisitResponse(
        visit_id=doc["visit_id"],
        patient_id=doc["patient_id"],
        patient_name=doc.get("patient_name"),
        visit_number=int(doc["visit_number"]),
        visit_date=doc["visit_date"],
        discharge_date=doc.get("discharge_date"),
        department=doc.get("department"),
        reason_for_visit=doc["reason_for_visit"],
        disease_type=doc.get("disease_type"),
        admission_status=doc.get("admission_status", "admitted"),
        discharge_disposition=doc.get("discharge_disposition"),
        length_of_stay_days=doc.get("length_of_stay_days"),
        is_30d_readmission=bool(doc.get("is_30d_readmission", False)),
        days_since_last_visit=doc.get("days_since_last_visit"),
        idempotent_replay=idempotent_replay,
        predictions=predictions or [],
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )


def record_patient_visit(
    patient_id: str,
    payload: PatientVisitCreateRequest,
    actor_id: str,
    idempotency_key: str | None = None,
) -> PatientVisitResponse:
    """Record a new hospital visit for an existing patient without duplicating patient_records."""
    patient = get_patient_record(patient_id)
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found.",
        )

    effective_key = payload.idempotency_key or (
        idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None
    )

    prev_visit = get_latest_visit_for_patient(patient_id)
    days_since_last: int | None = None
    is_30d_readmission = False
    if prev_visit is not None:
        ref_str = prev_visit.get("discharge_date") or prev_visit.get("visit_date")
        if ref_str:
            try:
                delta = (
                    date.fromisoformat(payload.visit_date) - date.fromisoformat(ref_str)
                ).days
                days_since_last = delta
                if prev_visit.get("discharge_date") and 0 <= delta <= 30:
                    is_30d_readmission = True
            except ValueError:
                pass

    visit_doc_payload = {
        "patient_name": patient.get("patient_name"),
        "visit_date": payload.visit_date,
        "discharge_date": payload.discharge_date,
        "department": payload.department,
        "reason_for_visit": payload.reason_for_visit,
        "disease_type": payload.disease_type or patient.get("disease_type"),
        "admission_status": payload.admission_status,
        "discharge_disposition": payload.discharge_disposition,
        "length_of_stay_days": payload.length_of_stay_days,
        "is_30d_readmission": is_30d_readmission,
        "days_since_last_visit": days_since_last,
        "created_by": actor_id,
    }

    created, is_replay = insert_visit_with_sequence(
        patient_id=patient_id,
        visit_payload=visit_doc_payload,
        idempotency_key=effective_key,
    )

    if not is_replay:
        total_visits = count_visits_for_patient(patient_id)
        latest = get_latest_visit_for_patient(patient_id) or created
        update_patient_record(
            patient_id,
            {
                "visit_count": total_visits,
                "customer_type": _customer_type(total_visits),
                "last_visit_date": latest["visit_date"],
                "current_admission_status": latest.get("admission_status"),
            },
        )
        log_audit_event(
            event_type="patient_visit_recorded",
            resource_type="patient_visits",
            resource_id=created["visit_id"],
            status="success",
            metadata={
                "actor_id": actor_id,
                "patient_id": patient_id,
                "visit_number": created["visit_number"],
                "admission_status": created["admission_status"],
                "is_30d_readmission": created["is_30d_readmission"],
            },
        )

    preds_map = _predictions_by_visit_ids([created["visit_id"]])
    return _to_visit_response(
        created,
        predictions=preds_map.get(created["visit_id"], []),
        idempotent_replay=is_replay,
    )


def get_patient_visits(
    patient_id: str,
    order: str = "desc",
) -> PatientVisitListResponse:
    """List all hospital visits for a patient along with associated predictions."""
    if get_patient_record(patient_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found.",
        )

    docs = list_visits_for_patient(patient_id, order=order, limit=200)
    total = count_visits_for_patient(patient_id)
    preds_map = _predictions_by_visit_ids([d["visit_id"] for d in docs])
    items = [
        _to_visit_response(d, predictions=preds_map.get(d["visit_id"], []))
        for d in docs
    ]

    latest = get_latest_visit_for_patient(patient_id)
    readm_count = sum(1 for d in docs if d.get("is_30d_readmission"))

    return PatientVisitListResponse(
        patient_id=patient_id,
        total_visits=total,
        customer_type=_customer_type(total),
        latest_visit_date=latest["visit_date"] if latest else None,
        current_admission_status=latest.get("admission_status") if latest else None,
        readmission_30d_count=readm_count,
        items=items,
        synthetic_data=True,
    )


def get_patient_visit_count(patient_id: str) -> PatientVisitCountResponse:
    """Return authoritative visit count from patient_visits."""
    if get_patient_record(patient_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found.",
        )

    total = count_visits_for_patient(patient_id)
    latest = get_latest_visit_for_patient(patient_id)
    readm_count = database["patient_visits"].count_documents(
        {"patient_id": patient_id, "is_30d_readmission": True}
    )

    return PatientVisitCountResponse(
        patient_id=patient_id,
        total_visits=total,
        customer_type=_customer_type(total),
        customer_label=_customer_label(total),
        latest_visit_date=latest["visit_date"] if latest else None,
        current_admission_status=latest.get("admission_status") if latest else None,
        readmission_30d_count=readm_count,
    )


def get_individual_visit(visit_id: str) -> PatientVisitResponse:
    """Retrieve a single visit record by visit_id."""
    doc = get_visit_by_id(visit_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Visit record not found.",
        )
    preds_map = _predictions_by_visit_ids([visit_id])
    return _to_visit_response(doc, predictions=preds_map.get(visit_id, []))


def get_recent_visits(
    limit: int = 50,
    skip: int = 0,
    patient_id: str | None = None,
    admission_status: str | None = None,
) -> RecentVisitsResponse:
    total, docs = list_recent_visits(
        limit=limit,
        skip=skip,
        patient_id=patient_id,
        admission_status=admission_status,
    )
    preds_map = _predictions_by_visit_ids([d["visit_id"] for d in docs])
    items = [
        _to_visit_response(d, predictions=preds_map.get(d["visit_id"], []))
        for d in docs
    ]
    return RecentVisitsResponse(
        total=total,
        limit=limit,
        skip=skip,
        items=items,
        synthetic_data=True,
    )


def get_visit_dashboard_summary() -> VisitDashboardSummaryResponse:
    counts = get_dashboard_visit_counts()
    return VisitDashboardSummaryResponse(
        **counts,
        readmission_window_days=30,
        synthetic_data=True,
        notice=(
            "Total visits count all unique encounter records in patient_visits. "
            "Subsequent visits are visits after a patient's first recorded visit. "
            "30-day readmissions count subsequent admissions occurring within 0–30 days "
            "of a prior recorded discharge date."
        ),
    )
