from pymongo import MongoClient
from pymongo.database import Database

from app.core.config import settings

client = MongoClient(
    settings.mongodb_uri,
    serverSelectionTimeoutMS=10000,
)

database: Database = client[settings.mongodb_database]


def check_database_connection() -> bool:
    client.admin.command("ping")
    return True


def ensure_all_indexes() -> None:
    """Create indexes idempotently across all approved collections."""
    from app.repositories.audit_repository import ensure_audit_indexes
    from app.repositories.care_gap_repository import ensure_care_gap_indexes
    from app.repositories.data_import_job_repository import (
        ensure_data_import_job_indexes,
    )
    from app.repositories.discharge_followup_repository import (
        ensure_discharge_followup_indexes,
    )
    from app.repositories.emergency_repository import ensure_emergency_indexes
    from app.repositories.intervention_repository import ensure_intervention_indexes
    from app.repositories.model_version_repository import ensure_model_version_indexes
    from app.repositories.patient_note_repository import ensure_patient_note_indexes
    from app.repositories.patient_repository import ensure_patient_indexes
    from app.repositories.pharmacy_repository import ensure_pharmacy_indexes
    from app.repositories.visit_repository import ensure_patient_visit_indexes
    from app.repositories.prediction_feedback_repository import (
        ensure_prediction_feedback_indexes,
    )
    from app.repositories.prediction_repository import ensure_prediction_indexes
    from app.repositories.user_repository import ensure_user_indexes

    ensure_prediction_indexes()
    ensure_patient_indexes()
    ensure_patient_visit_indexes()
    ensure_patient_note_indexes()
    ensure_discharge_followup_indexes()
    ensure_emergency_indexes()
    ensure_care_gap_indexes()
    ensure_pharmacy_indexes()
    ensure_intervention_indexes()
    ensure_audit_indexes()
    ensure_user_indexes()
    ensure_model_version_indexes()
    ensure_prediction_feedback_indexes()
    ensure_data_import_job_indexes()