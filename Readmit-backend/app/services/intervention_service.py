from collections import Counter

from app.repositories.audit_repository import log_audit_event
from app.repositories.intervention_repository import (
    create_intervention,
    get_intervention,
    get_intervention_history,
    list_intervention_outcome_projections,
    list_interventions,
    update_intervention,
)
from app.repositories.patient_repository import get_patient_record
from app.schemas.intervention import (
    VALID_STATUS_TRANSITIONS,
    InterventionCreate,
    InterventionOutcomeSummary,
    InterventionResponse,
    InterventionUpdate,
    validate_completion_date_str,
)


class InterventionNotFoundError(ValueError):
    """Raised when an intervention or target synthetic patient does not exist."""


def create_patient_intervention(
    payload: InterventionCreate,
    actor_id: str | None = None,
) -> InterventionResponse:
    """Create an outreach intervention for an existing synthetic patient record."""
    patient = get_patient_record(payload.patient_id, payload.discharge_date)
    if patient is None:
        raise InterventionNotFoundError(
            f"Synthetic patient record not found for patient_id={payload.patient_id}, "
            f"discharge_date={payload.discharge_date}"
        )

    doc = create_intervention(payload.model_dump())
    log_audit_event(
        event_type="intervention_created",
        resource_type="interventions",
        resource_id=doc["id"],
        status="success",
        metadata={
            "actor_id": actor_id,
            "intervention_type": doc["intervention_type"],
            "status": doc["status"],
        },
    )
    return InterventionResponse(**doc)


def get_patient_interventions(
    patient_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
) -> list[InterventionResponse]:
    """List interventions with optional patient_id and status filters."""
    docs = list_interventions(patient_id=patient_id, status=status, limit=limit)
    return [InterventionResponse(**doc) for doc in docs]


def update_patient_intervention(
    intervention_id: str,
    payload: InterventionUpdate,
    actor_id: str | None = None,
) -> InterventionResponse | None:
    """Update an intervention's status, outcome, completion_date, or notes."""
    existing = get_intervention(intervention_id)
    if existing is None:
        return None

    current_status = existing["status"]
    target_status = payload.status or current_status

    if payload.status is not None and payload.status != current_status:
        allowed = VALID_STATUS_TRANSITIONS.get(current_status, set())
        if payload.status not in allowed:
            raise ValueError(
                f"Invalid status transition from '{current_status}' to '{payload.status}'."
            )

    final_completion_date = (
        payload.completion_date
        if payload.completion_date is not None
        else existing.get("completion_date")
    )
    final_outcome = (
        payload.outcome if payload.outcome is not None else existing.get("outcome")
    )

    if target_status == "completed":
        validate_completion_date_str(final_completion_date)
        if not final_completion_date or not final_outcome:
            raise ValueError(
                "Completed interventions require both completion_date and outcome."
            )
    else:
        if payload.completion_date is not None:
            raise ValueError(
                "completion_date is only allowed when status is 'completed'."
            )
        if target_status in {"pending", "in_progress"} and payload.outcome is not None:
            raise ValueError(
                "outcome cannot be set while status is 'pending' or 'in_progress'."
            )

    doc = update_intervention(intervention_id, payload.model_dump())
    if doc is None:
        return None

    event_type = (
        "intervention_outcome_recorded"
        if target_status == "completed" or payload.outcome is not None
        else "intervention_updated"
    )
    log_audit_event(
        event_type=event_type,
        resource_type="interventions",
        resource_id=doc["id"],
        status="success",
        metadata={
            "actor_id": actor_id,
            "status": doc["status"],
            "outcome": doc.get("outcome"),
        },
    )
    return InterventionResponse(**doc)


def get_patient_intervention_history(
    patient_id: str,
    limit: int = 100,
) -> list[InterventionResponse]:
    """Return chronological intervention and outcome history for a synthetic patient."""
    docs = get_intervention_history(patient_id=patient_id, limit=limit)
    return [InterventionResponse(**doc) for doc in docs]


def get_intervention_outcome_summary(
    actor_id: str | None = None,
) -> InterventionOutcomeSummary:
    """Aggregate intervention statuses and outcomes without implying causality."""
    rows = list_intervention_outcome_projections()
    status_counts = Counter(str(r.get("status", "unknown")) for r in rows)
    outcome_counts = Counter(
        str(r["outcome"]) for r in rows if r.get("outcome") is not None
    )
    type_counts = Counter(str(r.get("intervention_type", "unknown")) for r in rows)

    log_audit_event(
        event_type="intervention_outcomes_summary_viewed",
        resource_type="interventions",
        status="success",
        metadata={"actor_id": actor_id, "total_interventions": len(rows)},
    )

    return InterventionOutcomeSummary(
        total_interventions=len(rows),
        by_status=dict(sorted(status_counts.items())),
        by_outcome=dict(sorted(outcome_counts.items())),
        by_intervention_type=dict(sorted(type_counts.items())),
        synthetic_data=True,
        notice=(
            "Descriptive outreach summary on synthetic prototype records only. "
            "Does not establish clinical efficacy or causality."
        ),
    )
