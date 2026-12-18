from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_roles
from app.repositories.audit_repository import log_audit_event
from app.repositories.patient_repository import (
    bulk_upsert_patient_records,
    update_patient_record,
)
from app.schemas.auth import UserResponse
from app.schemas.prediction import PredictionRequest, PredictionResponse
from app.services.prediction_service import MODEL_NAME, MODEL_VERSION, predict_readmission
from app.services.prediction_storage_service import save_prediction_result

router = APIRouter(prefix="/predictions", tags=["Predictions"])


def _detect_data_quality_warnings(payload: PredictionRequest) -> list[str]:
    """Return non-PII data-quality warning codes for extreme/boundary inputs."""
    warnings: list[str] = []
    if payload.age == 0 or payload.age >= 100:
        warnings.append("extreme_age")
    if payload.length_of_stay_days >= 30:
        warnings.append("extended_length_of_stay")
    if payload.medication_count >= 25:
        warnings.append("high_medication_count")
    if payload.prior_admissions_12m >= 8:
        warnings.append("high_prior_admissions")
    return warnings


@router.post("/predict", response_model=PredictionResponse)
def predict(
    payload: PredictionRequest,
    _: UserResponse = Depends(require_roles("admin", "clinician")),
) -> PredictionResponse:
    try:
        probability = predict_readmission(payload)
    except FileNotFoundError as exc:
        log_audit_event(
            event_type="prediction_failed",
            resource_type="prediction_results",
            status="failure",
            metadata={
                "error_type": "model_file_unavailable",
                "model_name": MODEL_NAME,
                "model_version": MODEL_VERSION,
            },
        )
        raise HTTPException(
            status_code=503,
            detail="The calibrated model file is unavailable.",
        ) from exc
    except Exception as exc:
        log_audit_event(
            event_type="prediction_failed",
            resource_type="prediction_results",
            status="failure",
            metadata={
                "error_type": "inference_error",
                "model_name": MODEL_NAME,
                "model_version": MODEL_VERSION,
            },
        )
        raise HTTPException(
            status_code=500,
            detail="Prediction failed.",
        ) from exc

    warnings = _detect_data_quality_warnings(payload)
    try:
        resolved_patient_id = payload.patient_id.strip() if payload.patient_id else None
        if (
            not resolved_patient_id
            and (
                probability > 0.60
                or (payload.patient_name and payload.patient_name.strip())
                or (payload.patient_photo and payload.patient_photo.strip())
                or (payload.disease_type and payload.disease_type.strip())
                or (payload.primary_phone and payload.primary_phone.strip())
                or (payload.alternate_phone and payload.alternate_phone.strip())
            )
        ):
            resolved_patient_id = f"SYN-EST-{uuid4().hex[:6].upper()}"
            synthetic_doc = {
                **payload.model_dump(exclude={"patient_id", "patient_name", "patient_photo", "disease_type", "primary_phone", "alternate_phone", "visit_id"}),
                "patient_id": resolved_patient_id,
                "discharge_date": datetime.now(timezone.utc).date().isoformat(),
                "readmitted_30d": 0,
                "synthetic_record": True,
                "status": "discharged",
            }
            if payload.patient_name and payload.patient_name.strip():
                synthetic_doc["patient_name"] = payload.patient_name.strip()
            elif probability > 0.60:
                synthetic_doc["patient_name"] = f"High-Risk Patient ({round(probability * 100)}%)"
            if payload.patient_photo and payload.patient_photo.strip():
                synthetic_doc["patient_photo"] = payload.patient_photo.strip()
            if payload.disease_type and payload.disease_type.strip():
                synthetic_doc["disease_type"] = payload.disease_type.strip()
            if payload.primary_phone and payload.primary_phone.strip():
                synthetic_doc["primary_phone"] = payload.primary_phone.strip()
            if payload.alternate_phone and payload.alternate_phone.strip():
                synthetic_doc["alternate_phone"] = payload.alternate_phone.strip()
            bulk_upsert_patient_records([synthetic_doc])
        elif resolved_patient_id and ((payload.primary_phone and payload.primary_phone.strip()) or (payload.alternate_phone and payload.alternate_phone.strip())):
            phone_updates: dict[str, str] = {}
            if payload.primary_phone and payload.primary_phone.strip():
                phone_updates["primary_phone"] = payload.primary_phone.strip()
            if payload.alternate_phone and payload.alternate_phone.strip():
                phone_updates["alternate_phone"] = payload.alternate_phone.strip()
            update_patient_record(resolved_patient_id, phone_updates)

        save_prediction_result(
            probability,
            data_quality_warnings=warnings,
            patient_name=payload.patient_name,
            disease_type=payload.disease_type,
            patient_id=resolved_patient_id,
            visit_id=payload.visit_id,
        )
        if resolved_patient_id:
            try:
                from app.repositories.patient_repository import get_patient_record
                from app.services.competition_h3_service import sync_hospital_patient_to_h3_weekly

                pt_doc = get_patient_record(resolved_patient_id)
                if pt_doc is not None:
                    sync_hospital_patient_to_h3_weekly(pt_doc, probability)
                from app.services.emergency_service import maybe_flag_critical_readmission_emergency
                maybe_flag_critical_readmission_emergency(
                    patient_id=resolved_patient_id,
                    probability=probability,
                    actor_id="prediction_api",
                )
            except Exception:
                pass
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Prediction succeeded, but saving the result to MongoDB failed.",
        ) from exc

    return PredictionResponse(
        probability=probability,
        model="Logistic Regression with sigmoid calibration",
        data_notice=(
            "Prototype output from a model trained on synthetic data; "
            "not for clinical use."
        ),
        patient_id=resolved_patient_id,
    )