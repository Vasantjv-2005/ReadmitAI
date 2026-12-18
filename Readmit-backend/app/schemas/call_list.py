from typing import Literal

from pydantic import BaseModel, Field


class CallListItem(BaseModel):
    patient_id: str
    patient_name: str | None = None
    disease_type: str | None = None
    discharge_date: str
    probability: float
    rank: int


class CallListResponse(BaseModel):
    total_records_scored: int
    list_limit: int
    synthetic_data: bool
    data_notice: str
    items: list[CallListItem]
    page: int = 1
    total_pages: int = 1
    total_eligible: int = 0
    week_start: str | None = None
    week_end: str | None = None
    tier_label: str | None = None


class NormalRecordItem(BaseModel):
    patient_id: str
    patient_name: str
    disease_type: str | None = None
    discharge_date: str
    probability: float
    source: str


class NormalRecordsResponse(BaseModel):
    threshold: float = 0.30
    total_normal_records: int
    synthetic_data: bool = True
    data_notice: str
    items: list[NormalRecordItem]


PriorityCategory = Literal["CALL_FIRST", "CALL_NEXT", "CALL_LATER"]


class AiPriorityItem(BaseModel):
    patient_id: str
    patient_name: str | None = None
    disease_type: str | None = None
    discharge_date: str
    days_since_discharge: int = 0
    probability: float
    risk_category: str
    prediction_date: str | None = None
    priority_rank: int
    priority_score: float
    priority_category: PriorityCategory
    recommended_action: str
    priority_reasons: list[str] = Field(default_factory=list)
    contributing_factors: list[str] = Field(default_factory=list)
    last_contact_date: str | None = None
    followup_status: str = "pending"
    unsuccessful_attempts: int = 0
    next_followup_date: str | None = None
    scheduled_call_date: str | None = None
    call_schedule_label: str | None = None
    call_window: str = "Week 1 (Within 1 week)"
    assigned_staff: str | None = None
    primary_phone: str | None = None
    alternate_phone: str | None = None
    email: str | None = None
    clinical_urgency_note: str


class AiPriorityQueueResponse(BaseModel):
    total_eligible: int
    call_first_count: int
    call_next_count: int
    call_later_count: int
    overdue_count: int
    week1_count: int = 0
    week2_count: int = 0
    week3_plus_count: int = 0
    weekly_capacity: int = 50
    items: list[AiPriorityItem]
    policy_notice: str
    clinical_safety_notice: str


class AiPriorityDetailResponse(BaseModel):
    item: AiPriorityItem
    shap_factors: list[dict] = Field(default_factory=list)
    contact_details: dict = Field(default_factory=dict)
    intervention_history: list[dict] = Field(default_factory=list)
    followup_tasks: list[dict] = Field(default_factory=list)
    model_vs_clinical_notice: str


class PriorityContactAttemptRequest(BaseModel):
    outcome: Literal[
        "reached",
        "no_answer",
        "voicemail",
        "callback_requested",
        "appointment_booked",
        "escalated",
        "declined",
    ]
    notes: str | None = Field(default=None, max_length=500)
    next_followup_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class PriorityContactAttemptResponse(BaseModel):
    recorded: bool = True
    patient_id: str
    followup_status: str
    unsuccessful_attempts: int
    last_contact_date: str
    next_followup_date: str | None = None
    priority_category: PriorityCategory
    priority_score: float
    intervention_id: str