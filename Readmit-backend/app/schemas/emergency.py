from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.patient import PatientCreateRequest

EmergencyStatus = Literal[
    "open",
    "awaiting_clinical_assessment",
    "under_assessment",
    "escalated",
    "assigned",
    "in_progress",
    "resolved",
    "closed",
]

ClinicalPriority = Literal["critical", "urgent", "priority", "routine_assessment"]

TriageStatus = Literal[
    "awaiting_clinical_assessment",
    "under_assessment",
    "assessed",
    "escalated",
]


class EmergencyStatusHistoryEntry(BaseModel):
    previous_status: str | None = None
    new_status: str
    changed_by: str
    changed_by_name: str | None = None
    changed_at: datetime
    reason: str | None = None


class EmergencyActionEntry(BaseModel):
    action_type: str
    description: str
    actor_id: str
    actor_name: str | None = None
    actor_role: str | None = None
    timestamp: datetime


class EmergencyEscalationEntry(BaseModel):
    escalated_by: str
    escalated_by_name: str | None = None
    escalated_to_role: str | None = None
    escalated_to_department: str | None = None
    reason: str
    timestamp: datetime


class EmergencyResolutionRecord(BaseModel):
    summary: str = Field(min_length=3, max_length=1000)
    outcome: Literal[
        "stabilized",
        "admitted_to_hospital",
        "transferred_to_ed",
        "outpatient_follow_up",
        "resolved_remotely",
        "other",
    ]
    resolved_by: str
    resolved_by_name: str | None = None
    resolved_at: datetime


class EmergencyRegisterRequest(BaseModel):
    patient_id: str | None = Field(default=None, max_length=64)
    new_patient: PatientCreateRequest | None = None
    reported_reason: str = Field(min_length=3, max_length=1000)
    reported_at: str | None = Field(default=None, max_length=64)
    reporter_name: str | None = Field(default=None, max_length=120)
    reporter_phone: str | None = Field(default=None, max_length=32)
    reporter_relation: str | None = Field(default=None, max_length=60)
    idempotency_key: str | None = Field(default=None, max_length=120)

    @field_validator("reported_reason")
    @classmethod
    def strip_required(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Field cannot be blank.")
        return s


class EmergencyAssessmentRequest(BaseModel):
    clinical_priority: ClinicalPriority
    assessment_notes: str = Field(min_length=3, max_length=2000)
    required_action: str = Field(min_length=2, max_length=500)
    assigned_department: str | None = Field(default=None, max_length=100)
    assigned_to: str | None = Field(default=None, max_length=64)
    escalate_immediately: bool = False


class EmergencyAssignRequest(BaseModel):
    assigned_to: str | None = Field(default=None, max_length=64)
    assigned_department: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=500)


class EmergencyStatusUpdateRequest(BaseModel):
    status: EmergencyStatus
    reason: str | None = Field(default=None, max_length=500)


class EmergencyEscalateRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)
    escalated_to_role: str | None = Field(default="clinician", max_length=40)
    escalated_to_department: str | None = Field(default="Emergency Medicine", max_length=100)


class EmergencyResolveRequest(BaseModel):
    summary: str = Field(min_length=3, max_length=1000)
    outcome: Literal[
        "stabilized",
        "admitted_to_hospital",
        "transferred_to_ed",
        "outpatient_follow_up",
        "resolved_remotely",
        "other",
    ] = "stabilized"


class EmergencyCaseResponse(BaseModel):
    case_id: str
    patient_id: str
    patient_name: str | None = None
    reported_reason: str
    reported_at: str
    reported_by: str
    reporter_name: str | None = None
    reporter_phone: str | None = None
    reporter_relation: str | None = None
    triage_status: str = "awaiting_clinical_assessment"
    clinical_priority: ClinicalPriority | None = None
    assessment_notes: str | None = None
    required_action: str | None = None
    assessed_by: str | None = None
    assessed_by_name: str | None = None
    assessed_at: datetime | None = None
    assigned_to: str | None = None
    assigned_to_name: str | None = None
    assigned_to_role: str | None = None
    assigned_department: str | None = None
    assigned_at: datetime | None = None
    status: EmergencyStatus = "awaiting_clinical_assessment"
    status_history: list[EmergencyStatusHistoryEntry] = Field(default_factory=list)
    escalation_history: list[EmergencyEscalationEntry] = Field(default_factory=list)
    actions_taken: list[EmergencyActionEntry] = Field(default_factory=list)
    resolution: EmergencyResolutionRecord | None = None
    idempotency_key: str | None = None
    idempotent_replay: bool = False
    created_at: datetime
    updated_at: datetime


class EmergencyDashboardResponse(BaseModel):
    total_emergency_cases: int = 0
    awaiting_clinical_assessment: int = 0
    critical_cases: int = 0
    urgent_cases: int = 0
    in_progress_cases: int = 0
    resolved_cases: int = 0
    weekly_routine_selected: int = 0
    weekly_routine_capacity: int = 50
    weekly_routine_full: bool = False
    emergency_queue_active: int = 0


class StaffWorkloadItem(BaseModel):
    staff_id: str
    name: str
    role: str
    email: str
    active_emergency_cases: int = 0
