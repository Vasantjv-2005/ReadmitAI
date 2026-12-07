from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_roles
from app.repositories.audit_repository import log_audit_event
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
        save_prediction_result(probability, data_quality_warnings=warnings)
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
    )