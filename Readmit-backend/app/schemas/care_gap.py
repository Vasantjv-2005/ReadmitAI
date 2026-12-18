from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

CareGapCategory = Literal[
    "missing_appointment",
    "overdue_followup_call",
    "incomplete_medication_review",
    "missing_discharge_acknowledgement",
    "unresolved_followup_task",
    "unassigned_followup_task",
    "repeated_care_gap",
]

CareGapSeverity = Literal["high", "medium", "low"]
CareGapStatus = Literal["open", "resolved"]


class CareGapResponse(BaseModel):
    gap_id: str
    patient_id: str
    patient_name: str | None = None
    discharge_plan_id: str
    task_id: str | None = None
    gap_category: CareGapCategory
    description: str
    severity: CareGapSeverity
    priority_reason: str
    detection_date: str
    due_date: str | None = None
    status: CareGapStatus
    assigned_staff_id: str | None = None
    assigned_staff_name: str | None = None
    resolution_date: str | None = None
    resolution_notes: str | None = None
    resolved_by: str | None = None
    created_at: datetime
    updated_at: datetime


class CareGapResolveRequest(BaseModel):
    resolution_notes: str | None = Field(default=None, max_length=500)


class CareGapDetectResponse(BaseModel):
    scanned_plans: int
    scanned_tasks: int
    newly_overdue_tasks: int
    gaps_created: int
    gaps_updated: int
    notifications_created: int
    detected_at: datetime
    gaps: list[CareGapResponse] = Field(default_factory=list)


class CareNotificationResponse(BaseModel):
    notification_id: str
    recipient_user_id: str
    patient_id: str | None = None
    related_task_id: str | None = None
    related_gap_id: str | None = None
    category: str
    message: str
    is_read: bool = False
    created_at: datetime


class PatientCareGapSummaryResponse(BaseModel):
    patient_id: str
    patient_name: str | None = None
    latest_discharge_date: str | None = None
    discharge_plans: list[dict] = Field(default_factory=list)
    tasks: list[dict] = Field(default_factory=list)
    task_progress: dict[str, int] = Field(default_factory=dict)
    care_gaps: list[CareGapResponse] = Field(default_factory=list)
    repeated_gap_categories: list[dict] = Field(default_factory=list)
    coordination_timeline: list[dict] = Field(default_factory=list)
    notice: str


class CareGapOverviewResponse(BaseModel):
    total_active_gaps: int = 0
    high_priority_gaps: int = 0
    medium_priority_gaps: int = 0
    low_priority_gaps: int = 0
    resolved_gaps: int = 0
    care_gap_resolution_rate: float = 0.0
    total_tasks: int = 0
    completed_tasks: int = 0
    pending_tasks: int = 0
    overdue_tasks: int = 0
    tasks_due_today: int = 0
    unassigned_tasks: int = 0
    task_completion_rate: float = 0.0
    gaps_by_category: list[dict] = Field(default_factory=list)
    gaps_by_priority: list[dict] = Field(default_factory=list)
    resolution_history: list[CareGapResponse] = Field(default_factory=list)
    patient_gaps: list[CareGapResponse] = Field(default_factory=list)
    patient_diet_plans: list[dict] = Field(default_factory=list)
    denominator_definitions: dict[str, str] = Field(default_factory=dict)
    synthetic_data: bool = True
    notice: str
