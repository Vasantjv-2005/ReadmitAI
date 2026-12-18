from fastapi import APIRouter, Depends, Header, Query, status

from app.api.deps import require_roles
from app.repositories.intervention_repository import get_intervention_history
from app.repositories.patient_note_repository import list_patient_notes
from app.repositories.prediction_repository import list_predictions_for_patient
from app.schemas.auth import UserResponse
from app.schemas.patient import (
    ContactActionRequest,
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
    TimelineEvent,
)
from app.schemas.visit import (
    PatientVisitCountResponse,
    PatientVisitCreateRequest,
    PatientVisitListResponse,
    PatientVisitResponse,
)
from app.services.patient_360_service import (
    add_patient_note,
    create_patient,
    edit_patient_note,
    get_patient_360_profile,
    get_patient_contact_details,
    get_patient_self_history,
    get_patient_timeline,
    list_patients,
    record_patient_contact_action,
    score_and_save_patient_prediction,
    update_patient,
    update_patient_contact,
)
from app.services.visit_service import (
    get_patient_visit_count,
    get_patient_visits,
    record_patient_visit,
)

router = APIRouter(prefix="/patients", tags=["Patients & Patient 360°"])


@router.post("", response_model=PatientRecord, status_code=status.HTTP_201_CREATED)
def create_patient_endpoint(
    payload: PatientCreateRequest,
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> PatientRecord:
    return create_patient(payload, actor_id=current_user.id)


@router.get("", response_model=PatientRecordListResponse)
def list_patients_endpoint(
    search: str | None = Query(default=None, max_length=100),
    risk_tier: str | None = Query(default=None, pattern="^(high|moderate|normal)$"),
    limit: int = Query(default=50, ge=1, le=200),
    skip: int = Query(default=0, ge=0),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> PatientRecordListResponse:
    return list_patients(
        search=search,
        risk_tier=risk_tier,
        limit=limit,
        skip=skip,
    )


@router.get("/me/history", response_model=PatientSelfHistoryResponse)
def get_my_patient_history_endpoint(
    current_user: UserResponse = Depends(require_roles("patient")),
) -> PatientSelfHistoryResponse:
    return get_patient_self_history(current_user)


@router.get("/{patient_id}", response_model=Patient360Response)
def get_patient_360_endpoint(
    patient_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> Patient360Response:
    return get_patient_360_profile(patient_id)


@router.get("/{patient_id}/contact", response_model=PatientContactResponse)
def get_patient_contact_endpoint(
    patient_id: str,
    current_user: UserResponse = Depends(
        require_roles("admin", "clinician", "care_team", "nurse", "patient")
    ),
) -> PatientContactResponse:
    return get_patient_contact_details(patient_id, current_user)


@router.patch("/{patient_id}/contact", response_model=PatientContactResponse)
def update_patient_contact_endpoint(
    patient_id: str,
    payload: PatientContactUpdateRequest,
    current_user: UserResponse = Depends(
        require_roles("admin", "clinician", "care_team", "nurse")
    ),
) -> PatientContactResponse:
    return update_patient_contact(patient_id, payload, current_user)


@router.post("/{patient_id}/contact-actions")
def record_patient_contact_action_endpoint(
    patient_id: str,
    payload: ContactActionRequest,
    current_user: UserResponse = Depends(
        require_roles("admin", "clinician", "care_team", "nurse")
    ),
) -> dict:
    return record_patient_contact_action(patient_id, payload, current_user)


@router.patch("/{patient_id}", response_model=PatientRecord)
def update_patient_endpoint(
    patient_id: str,
    payload: PatientUpdateRequest,
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> PatientRecord:
    return update_patient(patient_id, payload, actor_id=current_user.id)


@router.get("/{patient_id}/predictions", response_model=list[PatientPredictionItem])
def get_patient_predictions_endpoint(
    patient_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> list[PatientPredictionItem]:
    # Validate patient exists via 360 lookup
    profile = get_patient_360_profile(patient_id)
    return profile.risk_overview.predictions


@router.post(
    "/{patient_id}/predict",
    response_model=PatientPredictionItem,
    status_code=status.HTTP_201_CREATED,
)
def score_patient_endpoint(
    patient_id: str,
    visit_id: str | None = Query(default=None, max_length=64),
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> PatientPredictionItem:
    return score_and_save_patient_prediction(
        patient_id,
        actor_id=current_user.id,
        visit_id=visit_id,
    )


@router.post(
    "/{patient_id}/visits",
    response_model=PatientVisitResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_patient_visit_endpoint(
    patient_id: str,
    payload: PatientVisitCreateRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> PatientVisitResponse:
    return record_patient_visit(
        patient_id,
        payload,
        actor_id=current_user.id,
        idempotency_key=idempotency_key,
    )


@router.get("/{patient_id}/visits", response_model=PatientVisitListResponse)
def list_patient_visits_endpoint(
    patient_id: str,
    order: str = Query(default="desc", pattern="^(asc|desc)$"),
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> PatientVisitListResponse:
    return get_patient_visits(patient_id, order=order)


@router.get("/{patient_id}/visits/count", response_model=PatientVisitCountResponse)
def get_patient_visit_count_endpoint(
    patient_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> PatientVisitCountResponse:
    return get_patient_visit_count(patient_id)


@router.get("/{patient_id}/interventions")
def get_patient_interventions_endpoint(
    patient_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> list[dict]:
    get_patient_360_profile(patient_id)
    return get_intervention_history(patient_id, limit=100)


@router.get("/{patient_id}/timeline", response_model=list[TimelineEvent])
def get_patient_timeline_endpoint(
    patient_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> list[TimelineEvent]:
    return get_patient_timeline(patient_id)


@router.get("/{patient_id}/notes", response_model=list[PatientNoteResponse])
def get_patient_notes_endpoint(
    patient_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician", "care_team")),
) -> list[PatientNoteResponse]:
    get_patient_360_profile(patient_id)
    return [PatientNoteResponse(**n) for n in list_patient_notes(patient_id)]


@router.post(
    "/{patient_id}/notes",
    response_model=PatientNoteResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_patient_note_endpoint(
    patient_id: str,
    payload: PatientNoteCreate,
    current_user: UserResponse = Depends(
        require_roles("admin", "clinician", "care_team")
    ),
) -> PatientNoteResponse:
    return add_patient_note(patient_id, payload, author=current_user)


@router.patch("/{patient_id}/notes/{note_id}", response_model=PatientNoteResponse)
def update_patient_note_endpoint(
    patient_id: str,
    note_id: str,
    payload: PatientNoteUpdate,
    current_user: UserResponse = Depends(
        require_roles("admin", "clinician", "care_team")
    ),
) -> PatientNoteResponse:
    return edit_patient_note(patient_id, note_id, payload, actor=current_user)
