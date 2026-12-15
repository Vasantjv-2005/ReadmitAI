from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


H3CallStatus = Literal["pending", "attempted", "contacted", "completed", "escalated", "unreachable"]
H3StaffRole = Literal["Nurse 1", "Nurse 2", "Pharmacist"]


class H3PrioritizationUpdateRequest(BaseModel):
    assigned_staff: H3StaffRole | None = None
    call_status: H3CallStatus | None = None
    increment_attempt: bool = False
    outcome: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=500)


class H3InterventionCreateRequest(BaseModel):
    encounter_id: str = Field(min_length=1, max_length=64)
    week_start: str = Field(min_length=8, max_length=20)
    assigned_staff: H3StaffRole
    intervention_type: str = Field(min_length=2, max_length=200)
    priority: Literal["critical", "high", "moderate", "low"] = "high"
    notes: str | None = Field(default=None, max_length=500)


class H3InterventionUpdateRequest(BaseModel):
    status: Literal["planned", "in_progress", "completed", "escalated", "cancelled"] | None = None
    assigned_staff: H3StaffRole | None = None
    attempt_count_delta: int = Field(default=0, ge=0, le=10)
    outcome: str | None = Field(default=None, max_length=200)
    escalated: bool | None = None
    notes: str | None = Field(default=None, max_length=500)


class H3SyncResponse(BaseModel):
    model_version: str
    evaluations_synced: int
    predictions_synced: int
    prioritization_rows_synced: int
    fairness_audits_synced: int
    submission_valid: bool
    synced_at: datetime


class H3WeeklyReportResponse(BaseModel):
    week_start: str
    total_eligible_discharges: int
    selected_count: int
    weekly_capacity: int = 50
    capacity_utilization_pct: float
    staff_breakdown: dict[str, int]
    priority_distribution: dict[str, int]
    call_status_distribution: dict[str, int]
    items: list[dict[str, Any]]
    fairness_warnings: list[str]
    responsibility_notice: str
