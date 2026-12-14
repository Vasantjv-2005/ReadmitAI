from app.repositories.audit_repository import log_audit_event
from app.repositories.model_version_repository import get_active_model_version
from app.repositories.prediction_repository import (
    COLLECTION_NAME,
    insert_prediction_result,
)
from app.services.prediction_service import MODEL_NAME, MODEL_VERSION


def save_prediction_result(
    probability: float,
    data_quality_warnings: list[str] | None = None,
    patient_name: str | None = None,
    disease_type: str | None = None,
    patient_id: str | None = None,
    visit_id: str | None = None,
) -> str:
    """
    Save a prediction result without storing the submitted input fields.
    The model was trained using synthetic data; this is not a clinical record.
    """
    warnings = data_quality_warnings or []
    active_model = get_active_model_version(MODEL_NAME)
    resolved_name = active_model["model_name"] if active_model else MODEL_NAME
    resolved_version = active_model["version"] if active_model else MODEL_VERSION

    prediction_id = insert_prediction_result(
        probability=probability,
        model_name=resolved_name,
        model_version=resolved_version,
        data_quality_warnings=warnings,
        patient_name=patient_name,
        disease_type=disease_type,
        patient_id=patient_id,
        visit_id=visit_id,
    )
    log_audit_event(
        event_type="prediction_saved",
        resource_type=COLLECTION_NAME,
        resource_id=prediction_id,
        status="success",
        metadata={
            "model_name": resolved_name,
            "model_version": resolved_version,
            "warning_count": len(warnings),
        },
    )
    return prediction_id