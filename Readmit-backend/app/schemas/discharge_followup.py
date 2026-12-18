from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

FollowupPlanStatus = Literal["active", "completed", "overdue", "cancelled"]
TaskStatus = Literal["pending", "in_progress", "completed", "overdue", "cancelled"]
TaskPriority = Literal["high", "medium", "low"]

TaskCategory = Literal[
    "followup_appointment_scheduling",
    "post_discharge_phone_call",
    "medication_reconciliation_review",
    "discharge_instruction_acknowledgement",
    "specialist_followup_coordination",
    "laboratory_diagnostic_followup",
    "patient_education_followup",
    "custom_clinician_task",
]


class DischargeFollowupCreate(BaseModel):
    patient_id: str = Field(min_length=1, max_length=64)
    visit_id: str | None = Field(default=None, max_length=64)
    discharge_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    discharge_summary_ref: str | None = Field(default=None, max_length=160)
    assigned_staff_id: str | None = Field(default=None, max_length=64)
    followup_due_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    required_activities: list[TaskCategory] = Field(
        default_factory=lambda: [
            "followup_appointment_scheduling",
            "post_discharge_phone_call",
            "medication_reconciliation_review",
            "discharge_instruction_acknowledgement",
        ]
    )
    notes: str | None = Field(default=None, max_length=500)


class DischargeFollowupUpdate(BaseModel):
    assigned_staff_id: str | None = Field(default=None, max_length=64)
    followup_due_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    status: FollowupPlanStatus | None = None
    discharge_summary_ref: str | None = Field(default=None, max_length=160)
    required_activities: list[TaskCategory] | None = None
    notes: str | None = Field(default=None, max_length=500)


class DischargeFollowupResponse(BaseModel):
    plan_id: str
    patient_id: str
    patient_name: str | None = None
    visit_id: str | None = None
    discharge_date: str
    discharge_summary_ref: str | None = None
    assigned_staff_id: str | None = None
    assigned_staff_name: str | None = None
    followup_due_date: str
    status: FollowupPlanStatus
    required_activities: list[str] = Field(default_factory=list)
    diet_plan: dict | None = None
    notes: str | None = None
    created_by: str
    created_at: datetime
    updated_at: datetime


class CareFollowupTaskCreate(BaseModel):
    discharge_plan_id: str = Field(min_length=1, max_length=64)
    patient_id: str = Field(min_length=1, max_length=64)
    task_category: TaskCategory
    description: str = Field(min_length=2, max_length=300)
    assigned_staff_id: str | None = Field(default=None, max_length=64)
    due_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    priority: TaskPriority = "medium"
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=128)

    @field_validator("description")
    @classmethod
    def strip_desc(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 2:
            raise ValueError("description must be at least 2 characters.")
        return stripped


class CareFollowupTaskUpdate(BaseModel):
    assigned_staff_id: str | None = Field(default=None, max_length=64)
    due_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    status: TaskStatus | None = None
    priority: TaskPriority | None = None
    description: str | None = Field(default=None, min_length=2, max_length=300)


class CareFollowupTaskCompleteRequest(BaseModel):
    completion_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    completion_notes: str | None = Field(default=None, max_length=500)


class CareFollowupTaskResponse(BaseModel):
    task_id: str
    patient_id: str
    patient_name: str | None = None
    discharge_plan_id: str
    task_category: TaskCategory
    description: str
    assigned_staff_id: str | None = None
    assigned_staff_name: str | None = None
    due_date: str
    completion_date: str | None = None
    completed_by: str | None = None
    status: TaskStatus
    is_overdue: bool = False
    priority: TaskPriority
    completion_notes: str | None = None
    idempotent_replay: bool = False
    created_at: datetime
    updated_at: datetime
