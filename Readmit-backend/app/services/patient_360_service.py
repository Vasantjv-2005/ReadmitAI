from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException, status
import pandas as pd
from pymongo.errors import DuplicateKeyError

from app.core.database import database
from app.repositories.audit_repository import log_audit_event
from app.repositories.emergency_repository import list_emergency_cases
from app.repositories.intervention_repository import get_intervention_history
from app.repositories.patient_note_repository import (
    create_patient_note,
    get_patient_note_by_id,
    list_patient_notes,
    update_patient_note,
)
from app.repositories.patient_repository import (
    count_patient_records,
    create_patient_record,
    get_patient_record,
    list_patient_records,
    update_patient_record,
)
from app.repositories.prediction_feedback_repository import list_prediction_feedback
from app.repositories.prediction_repository import list_predictions_for_patient
from app.repositories.visit_repository import (
    get_visit_by_id,
    get_visit_stats_for_patients,
    list_visits_for_patient,
)
from app.schemas.auth import UserResponse
from app.schemas.patient import (
    ContactActionRequest,
    EmergencyContactInfo,
    MedicalHistoryBundle,
    MedicalHistoryRecord,
    Patient360Response,
    PatientContactResponse,
    PatientContactUpdateRequest,
    PatientCreateRequest,
    PatientNoteCreate,
    PatientNoteResponse,
    PatientNoteUpdate,
    PatientPredictionItem,
    PatientRecord,
    PatientRecordListResponse,
    PatientSelfHistoryResponse,
    PatientUpdateRequest,
    RiskOverview,
    TimelineEvent,
    VisitOverview,
)
from app.services.visit_service import (
    _customer_label,
    _customer_type,
    get_patient_visits,
)
from app.services.prediction_service import (
    MODEL_NAME,
    MODEL_VERSION,
    load_model,
)
from app.services.prediction_storage_service import save_prediction_result

MODEL_FEATURES = [
    "age",
    "prior_admissions_12m",
    "ed_visits_12m",
    "chronic_condition_count",
    "length_of_stay_days",
    "medication_count",
    "follow_up_scheduled",
    "sex",
    "payer",
    "discharge_disposition",
]


def _classify_risk(probability: float | None) -> str:
    if probability is None:
        return "unscored"
    if probability >= 0.50:
        return "high"
    if probability >= 0.30:
        return "moderate"
    return "normal"


def create_patient(
    payload: PatientCreateRequest,
    actor_id: str,
    emergency_only: bool = False,
) -> PatientRecord:
    """Create a new synthetic patient record in MongoDB with a required patient_name."""
    patient_id = (
        payload.patient_id.strip()
        if payload.patient_id and payload.patient_id.strip()
        else f"SYN-PT-{uuid4().hex[:6].upper()}"
    )
    if get_patient_record(patient_id, payload.discharge_date) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Patient record '{patient_id}' on {payload.discharge_date} already exists.",
        )

    doc = {
        **payload.model_dump(exclude={"patient_id"}),
        "patient_id": patient_id,
        "synthetic_record": True,
        **({"emergency_only": True} if emergency_only else {}),
    }
    try:
        created = create_patient_record(doc)
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Patient record already exists.",
        ) from exc

    try:
        from app.schemas.prediction import PredictionRequest
        from app.services.competition_h3_service import sync_hospital_patient_to_h3_weekly
        from app.services.emergency_service import maybe_flag_critical_readmission_emergency
        from app.services.prediction_service import predict_readmission
        from app.services.prediction_storage_service import save_prediction_result

        pred_req = PredictionRequest(
            age=int(created.get("age") or 50),
            sex=str(created.get("sex") or "female"),
            payer=str(created.get("payer") or "Medicare"),
            prior_admissions_12m=int(created.get("prior_admissions_12m") or 0),
            ed_visits_12m=int(created.get("ed_visits_12m") or 0),
            chronic_condition_count=int(created.get("chronic_condition_count") or 0),
            length_of_stay_days=int(created.get("length_of_stay_days") or 1),
            medication_count=int(created.get("medication_count") or 0),
            discharge_disposition=str(created.get("discharge_disposition") or "home"),
            follow_up_scheduled=int(created.get("follow_up_scheduled") or 0),
        )
        prob = float(predict_readmission(pred_req))
        save_prediction_result(
            prob,
            patient_name=created.get("patient_name"),
            disease_type=created.get("disease_type"),
            patient_id=patient_id,
        )
        if not emergency_only:
            sync_hospital_patient_to_h3_weekly(created, prob)
        maybe_flag_critical_readmission_emergency(
            patient_id=patient_id,
            probability=prob,
            actor_id=actor_id,
        )
    except Exception:
        pass

    log_audit_event(
        event_type="patient_created",
        resource_type="patient_records",
        resource_id=patient_id,
        status="success",
        metadata={"actor_id": actor_id, "status": created.get("status", "discharged")},
    )
    return PatientRecord(**created)


def update_patient(
    patient_id: str,
    payload: PatientUpdateRequest,
    actor_id: str,
) -> PatientRecord:
    """Update patient details (including patient_name) and sync linked prediction_results."""
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        existing = get_patient_record(patient_id)
        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Patient record not found.",
            )
        return PatientRecord(**existing)

    updated = update_patient_record(patient_id, updates)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found.",
        )

    # Keep linked prediction_results patient_name consistent if updated
    if "patient_name" in updates and updates["patient_name"]:
        database["prediction_results"].update_many(
            {"patient_id": patient_id},
            {"$set": {"patient_name": updates["patient_name"]}},
        )

    log_audit_event(
        event_type="patient_updated",
        resource_type="patient_records",
        resource_id=patient_id,
        status="success",
        metadata={"actor_id": actor_id, "updated_fields": sorted(updates.keys())},
    )
    return PatientRecord(**updated)


def list_patients(
    search: str | None = None,
    risk_tier: str | None = None,
    limit: int = 50,
    skip: int = 0,
) -> PatientRecordListResponse:
    """List patients sorted by risk tier (Critical > High > Moderate > Low) with search & filter."""
    docs = list_patient_records(limit=None, skip=0, search=search)
    total = count_patient_records(search=search)

    if not docs:
        return PatientRecordListResponse(
            total=0,
            limit=limit,
            skip=skip,
            synthetic_data=True,
            items=[],
        )

    # Batch-fetch latest linked prediction_results for displayed patients
    patient_ids = list({d["patient_id"] for d in docs})
    latest_by_patient: dict[str, float] = {}
    if len(patient_ids) <= 200:
        for pred in (
            database["prediction_results"]
            .find({"patient_id": {"$in": patient_ids}})
            .sort("created_at", -1)
        ):
            pid = pred.get("patient_id")
            if pid and pid not in latest_by_patient:
                latest_by_patient[pid] = float(pred["probability"])

    # Score any unpredicted docs in the current page with the model so risk_tier is accurate
    unscored_docs = [d for d in docs if d["patient_id"] not in latest_by_patient]
    if unscored_docs:
        try:
            df = pd.DataFrame(unscored_docs)[MODEL_FEATURES]
            probs = load_model().predict_proba(df)[:, 1]
            for doc, prob in zip(unscored_docs, probs):
                latest_by_patient[doc["patient_id"]] = float(prob)
        except Exception:
            pass

    # Batch-fetch visit stats from patient_visits
    visit_stats = get_visit_stats_for_patients(patient_ids)

    enriched: list[PatientRecord] = []
    for doc in docs:
        prob = latest_by_patient.get(doc["patient_id"])
        tier = _classify_risk(prob)
        if risk_tier and tier != risk_tier:
            continue
        vstat = visit_stats.get(doc["patient_id"], {})
        vcount = int(vstat.get("visit_count", doc.get("visit_count", 0) or 0))
        clean_doc = {
            k: v
            for k, v in doc.items()
            if k not in {"visit_count", "customer_type", "last_visit_date", "current_admission_status"}
        }
        enriched.append(
            PatientRecord(
                **clean_doc,
                latest_probability=prob,
                risk_tier=tier,
                visit_count=vcount,
                customer_type=_customer_type(vcount),
                last_visit_date=vstat.get("latest_visit_date") or doc.get("last_visit_date"),
                current_admission_status=(
                    vstat.get("current_admission_status")
                    or doc.get("current_admission_status")
                ),
            )
        )

    def _tier_sort_key(item: PatientRecord) -> tuple[int, float, str]:
        prob = item.latest_probability
        if prob is None:
            band = 4
            neg_prob = 0.0
        else:
            pct = round(prob * 100)
            band = 0 if pct >= 80 else 1 if pct >= 60 else 2 if pct >= 30 else 3
            neg_prob = -prob
        return (band, neg_prob, "")

    enriched.sort(key=_tier_sort_key)

    if risk_tier:
        total = len(enriched)
    enriched = enriched[skip : skip + limit]

    return PatientRecordListResponse(
        total=total,
        limit=limit,
        skip=skip,
        synthetic_data=True,
        items=enriched,
    )


def score_and_save_patient_prediction(
    patient_id: str,
    actor_id: str,
    visit_id: str | None = None,
) -> PatientPredictionItem:
    """Run the calibrated model for an existing patient_record (and optional visit) and link the prediction."""
    patient = get_patient_record(patient_id)
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found.",
        )

    visit = None
    if visit_id:
        visit = get_visit_by_id(visit_id)
        if visit is None or visit.get("patient_id") != patient_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Visit record not found for this patient.",
            )

    features = {k: patient[k] for k in MODEL_FEATURES}
    if visit is not None:
        if visit.get("length_of_stay_days") is not None:
            features["length_of_stay_days"] = int(visit["length_of_stay_days"])
        if visit.get("discharge_disposition"):
            features["discharge_disposition"] = visit["discharge_disposition"]

    df = pd.DataFrame([features])
    probability = float(load_model().predict_proba(df)[0, 1])

    pred_id = save_prediction_result(
        probability=probability,
        patient_name=patient.get("patient_name"),
        disease_type=(visit.get("disease_type") if visit else None) or patient.get("disease_type"),
        patient_id=patient_id,
        visit_id=visit_id,
    )
    from app.services.emergency_service import maybe_flag_critical_readmission_emergency
    maybe_flag_critical_readmission_emergency(
        patient_id=patient_id,
        probability=probability,
        actor_id=actor_id,
    )
    preds = list_predictions_for_patient(patient_id, limit=1)
    if preds:
        doc = preds[0]
        return PatientPredictionItem(
            id=doc["id"],
            patient_id=doc.get("patient_id"),
            visit_id=doc.get("visit_id"),
            patient_name=doc.get("patient_name"),
            disease_type=doc.get("disease_type"),
            probability=float(doc["probability"]),
            risk_tier=str(doc.get("risk_tier") or _classify_risk(probability)),
            model_name=str(doc.get("model_name") or MODEL_NAME),
            model_version=str(doc.get("model_version") or MODEL_VERSION),
            created_at=doc["created_at"],
        )

    return PatientPredictionItem(
        id=pred_id,
        patient_id=patient_id,
        visit_id=visit_id,
        patient_name=patient.get("patient_name"),
        disease_type=(visit.get("disease_type") if visit else None) or patient.get("disease_type"),
        probability=probability,
        risk_tier=_classify_risk(probability),
        model_name=MODEL_NAME,
        model_version=MODEL_VERSION,
        created_at=datetime.now(timezone.utc),
    )


def _iso_str(value) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def get_patient_timeline(patient_id: str) -> list[TimelineEvent]:
    """Build a chronological timeline strictly from existing MongoDB records."""
    patient = get_patient_record(patient_id)
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found.",
        )

    events: list[TimelineEvent] = []
    if patient.get("created_at"):
        events.append(
            TimelineEvent(
                event_type="patient_registered",
                title="Patient record created",
                description=(
                    f"Record registered ({patient.get('patient_name') or patient_id})"
                ),
                timestamp=_iso_str(patient["created_at"]),
                source_collection="patient_records",
            )
        )

    events.append(
        TimelineEvent(
            event_type="discharge",
            title="Hospital discharge recorded",
            description=(
                f"Discharged ({patient['discharge_disposition'].replace('_', ' ')}) · "
                f"LOS {patient['length_of_stay_days']} days"
            ),
            timestamp=f"{patient['discharge_date']}T00:00:00+00:00",
            source_collection="patient_records",
        )
    )

    preds = list_predictions_for_patient(patient_id, limit=50)
    pred_ids = [p["id"] for p in preds]
    for p in preds:
        pct = round(float(p["probability"]) * 100)
        events.append(
            TimelineEvent(
                event_type="prediction",
                title=f"Readmission risk scored ({pct}%)",
                description=(
                    f"Model {p.get('model_name', MODEL_NAME)} "
                    f"v{p.get('model_version', MODEL_VERSION)}"
                ),
                timestamp=_iso_str(p["created_at"]),
                source_collection="prediction_results",
            )
        )

    if pred_ids:
        _, fb_docs = list_prediction_feedback(limit=100)
        for fb in fb_docs:
            if fb.get("prediction_id") in pred_ids:
                events.append(
                    TimelineEvent(
                        event_type="feedback",
                        title=f"Prediction feedback ({fb['category'].replace('_', ' ')})",
                        description=f"Status: {fb['review_status']}",
                        timestamp=_iso_str(fb["created_at"]),
                        source_collection="prediction_feedback",
                    )
                )

    for item in get_intervention_history(patient_id, limit=100):
        events.append(
            TimelineEvent(
                event_type="intervention_created",
                title=f"Intervention assigned: {item['intervention_type'].replace('_', ' ')}",
                description=f"Status: {item['status']}",
                timestamp=_iso_str(item["created_at"]),
                source_collection="interventions",
            )
        )
        if item.get("completion_date"):
            events.append(
                TimelineEvent(
                    event_type="intervention_completed",
                    title="Intervention completed",
                    description=(
                        f"Outcome: {str(item.get('outcome') or 'recorded').replace('_', ' ')}"
                    ),
                    timestamp=f"{item['completion_date']}T00:00:00+00:00",
                    source_collection="interventions",
                )
            )

    for v in list_visits_for_patient(patient_id, order="desc", limit=100):
        readm_tag = " · 30-day readmission" if v.get("is_30d_readmission") else ""
        dept = f"{v['department']} · " if v.get("department") else ""
        events.append(
            TimelineEvent(
                event_type="visit_recorded",
                title=f"Hospital Visit #{v['visit_number']} ({v['admission_status']})",
                description=f"{dept}{v['reason_for_visit']}{readm_tag}",
                timestamp=f"{v['visit_date']}T08:00:00+00:00",
                source_collection="patient_visits",
            )
        )
        if v.get("discharge_date") and v.get("admission_status") == "discharged":
            disp = (v.get("discharge_disposition") or "home").replace("_", " ")
            events.append(
                TimelineEvent(
                    event_type="visit_discharged",
                    title=f"Visit #{v['visit_number']} discharged",
                    description=f"Disposition: {disp}",
                    timestamp=f"{v['discharge_date']}T16:00:00+00:00",
                    source_collection="patient_visits",
                )
            )

    for note in list_patient_notes(patient_id, limit=100):
        events.append(
            TimelineEvent(
                event_type="clinician_note",
                title=f"Clinician note by {note.get('author_name', 'Staff')}",
                description=note["content"][:120],
                timestamp=_iso_str(note["created_at"]),
                source_collection="patient_notes",
            )
        )

    events.sort(key=lambda e: e.timestamp, reverse=True)
    return events


def get_patient_360_profile(patient_id: str) -> Patient360Response:
    """Aggregate complete Patient 360° profile from MongoDB."""
    patient = get_patient_record(patient_id)
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found.",
        )

    pred_docs = list_predictions_for_patient(patient_id, limit=50)
    pred_items = [
        PatientPredictionItem(
            id=p["id"],
            patient_id=p.get("patient_id"),
            visit_id=p.get("visit_id"),
            patient_name=p.get("patient_name"),
            disease_type=p.get("disease_type"),
            probability=float(p["probability"]),
            risk_tier=str(p.get("risk_tier") or _classify_risk(float(p["probability"]))),
            model_name=str(p.get("model_name") or MODEL_NAME),
            model_version=str(p.get("model_version") or MODEL_VERSION),
            created_at=p["created_at"],
        )
        for p in pred_docs
    ]

    if pred_items:
        latest_prob = pred_items[0].probability
        pred_date = pred_items[0].created_at
        m_name = pred_items[0].model_name
        m_ver = pred_items[0].model_version
    else:
        # Compute live baseline estimate from patient_records without fabricating DB history
        df = pd.DataFrame([{k: patient[k] for k in MODEL_FEATURES}])
        latest_prob = float(load_model().predict_proba(df)[0, 1])
        pred_date = None
        m_name = MODEL_NAME
        m_ver = MODEL_VERSION

    risk_overview = RiskOverview(
        latest_probability=latest_prob,
        risk_category=_classify_risk(latest_prob),
        prediction_date=pred_date,
        model_name=m_name,
        model_version=m_ver,
        predictions=pred_items,
    )

    interventions = get_intervention_history(patient_id, limit=100)
    pred_ids = {p.id for p in pred_items}
    feedback: list[dict] = []
    if pred_ids:
        _, all_fb = list_prediction_feedback(limit=200)
        feedback = [fb for fb in all_fb if fb.get("prediction_id") in pred_ids]

    visits_resp = get_patient_visits(patient_id, order="desc")
    total_admissions = sum(
        1 for v in visits_resp.items if v.admission_status in {"admitted", "discharged"}
    )
    if total_admissions == 0 and patient.get("discharge_date"):
        total_admissions = 1
    previous_readmissions = sum(
        1 for v in visits_resp.items if v.visit_number >= 2 or v.is_30d_readmission
    )
    latest_discharge_date = next(
        (v.discharge_date for v in visits_resp.items if v.discharge_date),
        patient.get("discharge_date"),
    )
    visit_summary = VisitOverview(
        total_visits=visits_resp.total_visits,
        total_admissions=total_admissions,
        previous_readmissions=previous_readmissions,
        customer_type=visits_resp.customer_type,
        customer_label=_customer_label(visits_resp.total_visits),
        latest_visit_date=visits_resp.latest_visit_date,
        latest_discharge_date=latest_discharge_date,
        current_admission_status=visits_resp.current_admission_status,
        readmission_30d_count=visits_resp.readmission_30d_count,
    )

    medical_history = _build_medical_history_bundle(
        patient=patient,
        visits=visits_resp.items,
        include_unpublished_docs=True,
    )

    notes = [PatientNoteResponse(**n) for n in list_patient_notes(patient_id, limit=100)]
    timeline = get_patient_timeline(patient_id)
    clean_patient = {
        k: v
        for k, v in patient.items()
        if k not in {"visit_count", "customer_type", "last_visit_date", "current_admission_status"}
    }

    return Patient360Response(
        patient=PatientRecord(
            **clean_patient,
            latest_probability=latest_prob,
            risk_tier=_classify_risk(latest_prob),
            visit_count=visits_resp.total_visits,
            customer_type=visits_resp.customer_type,
            last_visit_date=visits_resp.latest_visit_date,
            current_admission_status=visits_resp.current_admission_status,
        ),
        risk_overview=risk_overview,
        visit_summary=visit_summary,
        visits=visits_resp.items,
        medical_history=medical_history,
        interventions=interventions,
        emergency_cases=list_emergency_cases(patient_id=patient_id, limit=50),
        feedback=feedback,
        notes=notes,
        timeline=timeline,
        synthetic_data=True,
        notice=(
            "Synthetic-data prototype Patient 360° view. "
            "Predictions and records are for workflow demonstration only, not clinical care."
        ),
    )


def _build_medical_history_bundle(
    *,
    patient: dict,
    visits: list,
    include_unpublished_docs: bool,
) -> MedicalHistoryBundle:
    """Aggregate chronological medical history from existing MongoDB collections."""
    patient_id = patient["patient_id"]
    diagnoses: list[MedicalHistoryRecord] = []
    admissions: list[MedicalHistoryRecord] = []
    surgical_history: list[MedicalHistoryRecord] = []
    medications: list[MedicalHistoryRecord] = []
    consultations: list[MedicalHistoryRecord] = []
    reports_and_prescriptions: list[MedicalHistoryRecord] = []

    if patient.get("disease_type"):
        diagnoses.append(
            MedicalHistoryRecord(
                record_id=f"dx-baseline-{patient_id}",
                category="Diagnosis / Condition",
                title=str(patient["disease_type"]),
                details=(
                    f"Primary recorded condition · Chronic conditions: {patient.get('chronic_condition_count', 0)}"
                ),
                date=str(patient.get("discharge_date") or _iso_str(patient.get("created_at") or ""))[:10],
                source="patient_records",
            )
        )

    for idx, surg in enumerate(patient.get("surgical_history") or []):
        surgical_history.append(
            MedicalHistoryRecord(
                record_id=f"surg-{patient_id}-{idx}",
                category="Surgical History",
                title=str(surg),
                details="Recorded in patient clinical profile",
                date=str(patient.get("discharge_date") or "")[:10],
                source="patient_records",
            )
        )

    for v in visits:
        if v.disease_type:
            diagnoses.append(
                MedicalHistoryRecord(
                    record_id=f"dx-{v.visit_id}",
                    category="Visit Diagnosis",
                    title=str(v.disease_type),
                    details=v.reason_for_visit,
                    date=str(v.visit_date)[:10],
                    source="patient_visits",
                )
            )
        dept = f"{v.department} · " if v.department else ""
        disp = f" · Disposition: {v.discharge_disposition.replace('_', ' ')}" if v.discharge_disposition else ""
        readm = " · Confirmed 30-day readmission" if v.is_30d_readmission else ""
        admissions.append(
            MedicalHistoryRecord(
                record_id=f"adm-{v.visit_id}",
                category="Hospital Admission",
                title=f"Visit #{v.visit_number} ({v.admission_status})",
                details=f"{dept}{v.reason_for_visit}{disp}{readm}",
                date=str(v.visit_date)[:10],
                source="patient_visits",
            )
        )

    try:
        for order in database["pharmacy_orders"].find({"patient_id": patient_id}).sort("created_at", -1).limit(50):
            items = order.get("items") or []
            med_names = ", ".join(
                f"{it.get('medicine_name_snapshot', 'Medicine')} x{it.get('quantity', 1)}"
                for it in items
            ) or "Dispensed order"
            medications.append(
                MedicalHistoryRecord(
                    record_id=f"med-{order.get('order_number', order.get('_id'))}",
                    category="Medication History",
                    title=f"Pharmacy Order {order.get('order_number', '')}".strip(),
                    details=f"{med_names} · Status: {order.get('dispensing_status', 'pending')}",
                    date=_iso_str(order.get("created_at") or "")[:10],
                    source="pharmacy_orders",
                )
            )
    except Exception:
        pass

    try:
        for appt in database["appointments"].find({"patient_id": patient_id}).sort("created_at", -1).limit(50):
            consultations.append(
                MedicalHistoryRecord(
                    record_id=f"appt-{appt.get('appointment_id', appt.get('_id'))}",
                    category="Doctor Consultation",
                    title=str(appt.get("appointment_type", "follow_up")).replace("_", " ").title(),
                    details=(
                        f"Status: {appt.get('status', 'scheduled')}"
                        + (f" · Clinician: {appt['provider_name']}" if appt.get("provider_name") else "")
                        + (f" · Notes: {appt['notes']}" if appt.get("notes") else "")
                    ),
                    date=_iso_str(appt.get("scheduled_start") or appt.get("created_at") or "")[:10],
                    source="appointments",
                )
            )
    except Exception:
        pass

    try:
        doc_query: dict = {"patient_id": patient_id, "visibility_status": {"$ne": "archived"}}
        if not include_unpublished_docs:
            doc_query["visibility_status"] = "published"
        for doc in database["medical_documents"].find(doc_query).sort("report_date", -1).limit(100):
            reports_and_prescriptions.append(
                MedicalHistoryRecord(
                    record_id=str(doc.get("document_id") or doc.get("_id")),
                    category=str(doc.get("category") or "Medical Report"),
                    title=str(doc.get("title") or doc.get("original_filename") or "Medical Document"),
                    details=(
                        f"{doc.get('hospital_lab_name') or 'Clinic Report'} · "
                        f"{doc.get('verification_status', 'pending_review').replace('_', ' ')}"
                        + (f" · {doc['clinical_notes']}" if doc.get("clinical_notes") else "")
                    ),
                    date=str(doc.get("report_date") or _iso_str(doc.get("created_at") or ""))[:10],
                    source="medical_documents",
                    document_id=str(doc.get("document_id")) if doc.get("document_id") else None,
                )
            )
    except Exception:
        pass

    chronological = [
        *diagnoses,
        *admissions,
        *surgical_history,
        *medications,
        *consultations,
        *reports_and_prescriptions,
    ]
    chronological.sort(key=lambda r: r.date or "", reverse=True)

    return MedicalHistoryBundle(
        diagnoses=diagnoses,
        admissions=admissions,
        surgical_history=surgical_history,
        allergies=[str(a) for a in (patient.get("allergies") or [])],
        ongoing_treatments=[str(t) for t in (patient.get("ongoing_treatments") or [])],
        medications=medications,
        consultations=consultations,
        reports_and_prescriptions=reports_and_prescriptions,
        chronological_records=chronological,
    )


SENSITIVE_CONTACT_ROLES = {"admin", "clinician", "care_team", "nurse"}


def _find_patient_or_h3_contact(patient_id: str) -> tuple[dict | None, str]:
    patient = get_patient_record(patient_id)
    if patient is not None:
        return patient, "patient_records"
    for col_name in ("competition_h3_prioritization", "competition_h3_predictions"):
        h3 = database[col_name].find_one(
            {"$or": [{"encounter_id": patient_id}, {"patient_id": patient_id}]},
            {"_id": 0},
        )
        if h3 is not None:
            return {
                "patient_id": h3.get("encounter_id") or h3.get("patient_id") or patient_id,
                "patient_name": h3.get("patient_name") or h3.get("encounter_id") or patient_id,
                "primary_phone": h3.get("primary_phone"),
                "alternate_phone": h3.get("alternate_phone"),
                "email": h3.get("email"),
                "emergency_contact_name": h3.get("emergency_contact_name"),
                "emergency_contact_phone": h3.get("emergency_contact_phone"),
                "emergency_contact_relation": h3.get("emergency_contact_relation"),
                "current_address": h3.get("current_address"),
            }, col_name
    return None, ""


def get_patient_contact_details(
    patient_id: str,
    current_user: UserResponse,
) -> PatientContactResponse:
    """Retrieve patient contact details with RBAC, ownership checks, and audit logging."""
    if current_user.role == "patient":
        if not current_user.patient_id or current_user.patient_id != patient_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Patients may only view their own contact details.",
            )
    elif current_user.role not in SENSITIVE_CONTACT_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions to view patient contact details.",
        )

    patient, source_col = _find_patient_or_h3_contact(patient_id)
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found.",
        )

    authorized_sensitive = current_user.role in SENSITIVE_CONTACT_ROLES or (
        current_user.role == "patient" and current_user.patient_id == patient_id
    )
    emergency = None
    if authorized_sensitive and any(
        patient.get(k)
        for k in ("emergency_contact_name", "emergency_contact_phone", "emergency_contact_relation")
    ):
        emergency = EmergencyContactInfo(
            name=patient.get("emergency_contact_name"),
            phone=patient.get("emergency_contact_phone"),
            relation=patient.get("emergency_contact_relation"),
        )

    log_audit_event(
        event_type="patient_contact_viewed",
        resource_type="patient_records",
        resource_id=patient_id,
        status="success",
        metadata={
            "actor_id": current_user.id,
            "actor_role": current_user.role,
        },
    )

    return PatientContactResponse(
        patient_id=patient["patient_id"],
        patient_name=patient.get("patient_name"),
        primary_phone=patient.get("primary_phone"),
        alternate_phone=patient.get("alternate_phone"),
        email=patient.get("email"),
        emergency_contact=emergency,
        current_address=patient.get("current_address") if authorized_sensitive else None,
        authorized_for_sensitive=authorized_sensitive,
    )


def update_patient_contact(
    patient_id: str,
    payload: PatientContactUpdateRequest,
    current_user: UserResponse,
) -> PatientContactResponse:
    """Update patient contact fields (e.g. primary_phone) in patient_records or H3 collections."""
    updates = {k: (v.strip() if isinstance(v, str) else v) for k, v in payload.model_dump(exclude_unset=True).items()}
    updates = {k: (v if v != "" else None) for k, v in updates.items()}

    patient, source_col = _find_patient_or_h3_contact(patient_id)
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found.",
        )

    if updates:
        if source_col == "patient_records":
            update_patient_record(patient_id, updates)
        else:
            for col_name in ("competition_h3_prioritization", "competition_h3_predictions"):
                database[col_name].update_many(
                    {"$or": [{"encounter_id": patient_id}, {"patient_id": patient_id}]},
                    {"$set": {**updates, "updated_at": datetime.now(timezone.utc)}},
                )
        log_audit_event(
            event_type="patient_contact_updated",
            resource_type=source_col or "patient_records",
            resource_id=patient_id,
            status="success",
            metadata={
                "actor_id": current_user.id,
                "actor_role": current_user.role,
                "updated_fields": sorted(updates.keys()),
            },
        )

    return get_patient_contact_details(patient_id, current_user)


def record_patient_contact_action(
    patient_id: str,
    payload: ContactActionRequest,
    current_user: UserResponse,
) -> dict:
    """Record communication action (call, copy phone, email, appointment shortcut) in audit logs."""
    patient, _ = _find_patient_or_h3_contact(patient_id)
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found.",
        )
    log_audit_event(
        event_type=f"patient_contact_{payload.action}",
        resource_type="patient_records",
        resource_id=patient_id,
        status="success",
        metadata={
            "actor_id": current_user.id,
            "actor_role": current_user.role,
            "source_module": payload.source_module,
            "channel": payload.channel,
        },
    )
    return {"recorded": True, "patient_id": patient_id, "action": payload.action}


def get_patient_self_history(current_user: UserResponse) -> PatientSelfHistoryResponse:
    """Return strictly the authenticated patient's own authorized medical & visit history."""
    if current_user.role != "patient" or not current_user.patient_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Patient self-service history requires a linked patient account.",
        )
    patient_id = current_user.patient_id
    patient = get_patient_record(patient_id)
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Linked patient record not found.",
        )

    visits_resp = get_patient_visits(patient_id, order="desc")
    total_admissions = sum(
        1 for v in visits_resp.items if v.admission_status in {"admitted", "discharged"}
    )
    if total_admissions == 0 and patient.get("discharge_date"):
        total_admissions = 1
    previous_readmissions = sum(
        1 for v in visits_resp.items if v.visit_number >= 2 or v.is_30d_readmission
    )
    latest_discharge_date = next(
        (v.discharge_date for v in visits_resp.items if v.discharge_date),
        patient.get("discharge_date"),
    )
    visit_summary = VisitOverview(
        total_visits=visits_resp.total_visits,
        total_admissions=total_admissions,
        previous_readmissions=previous_readmissions,
        customer_type=visits_resp.customer_type,
        customer_label=_customer_label(visits_resp.total_visits),
        latest_visit_date=visits_resp.latest_visit_date,
        latest_discharge_date=latest_discharge_date,
        current_admission_status=visits_resp.current_admission_status,
        readmission_30d_count=visits_resp.readmission_30d_count,
    )
    medical_history = _build_medical_history_bundle(
        patient=patient,
        visits=visits_resp.items,
        include_unpublished_docs=False,
    )

    # Build patient-safe timeline (visits + published reports only, no internal staff notes)
    timeline: list[TimelineEvent] = []
    for v in visits_resp.items:
        dept = f"{v.department} · " if v.department else ""
        timeline.append(
            TimelineEvent(
                event_type="visit_recorded",
                title=f"Hospital Visit #{v.visit_number} ({v.admission_status})",
                description=f"{dept}{v.reason_for_visit}",
                timestamp=f"{v.visit_date}T08:00:00+00:00",
                source_collection="patient_visits",
            )
        )
    for rec in medical_history.reports_and_prescriptions:
        timeline.append(
            TimelineEvent(
                event_type="medical_report",
                title=f"{rec.category}: {rec.title}",
                description=rec.details,
                timestamp=f"{rec.date}T12:00:00+00:00" if rec.date else "",
                source_collection="medical_documents",
            )
        )
    timeline.sort(key=lambda e: e.timestamp, reverse=True)

    log_audit_event(
        event_type="patient_self_history_viewed",
        resource_type="patient_records",
        resource_id=patient_id,
        status="success",
        metadata={"actor_id": current_user.id},
    )

    return PatientSelfHistoryResponse(
        patient_id=patient_id,
        patient_name=patient.get("patient_name"),
        disease_type=patient.get("disease_type"),
        visit_summary=visit_summary,
        visits=visits_resp.items,
        medical_history=medical_history,
        timeline=timeline,
    )


def add_patient_note(
    patient_id: str,
    payload: PatientNoteCreate,
    author: UserResponse,
) -> PatientNoteResponse:
    if get_patient_record(patient_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient record not found.",
        )

    created = create_patient_note(
        patient_id=patient_id,
        content=payload.content,
        author_id=author.id,
        author_name=author.name,
        author_role=author.role,
    )
    log_audit_event(
        event_type="patient_note_created",
        resource_type="patient_notes",
        resource_id=created["id"],
        status="success",
        metadata={"actor_id": author.id, "patient_id": patient_id},
    )
    return PatientNoteResponse(**created)


def edit_patient_note(
    patient_id: str,
    note_id: str,
    payload: PatientNoteUpdate,
    actor: UserResponse,
) -> PatientNoteResponse:
    existing = get_patient_note_by_id(note_id)
    if existing is None or existing["patient_id"] != patient_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient note not found.",
        )
    if actor.role != "admin" and existing["author_id"] != actor.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the note author or an administrator can edit this note.",
        )
    updated = update_patient_note(note_id, payload.content)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient note not found.",
        )
    log_audit_event(
        event_type="patient_note_updated",
        resource_type="patient_notes",
        resource_id=note_id,
        status="success",
        metadata={"actor_id": actor.id, "patient_id": patient_id},
    )
    return PatientNoteResponse(**updated)
