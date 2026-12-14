from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ReadmissionClassification = Literal[
    "readmission_30d",
    "outside_window",
    "not_qualifying_encounter",
    "undetermined_missing_dates",
    "index_visit",
]


class RepeatVisitStatistics(BaseModel):
    total_hospital_visits: int = 0
    total_admissions: int = 0
    subsequent_visits: int = 0
    recorded_readmissions: int = 0
    readmission_window_days: int = 30
    undetermined_readmissions: int = 0
    distinct_recorded_conditions: int = 0
    average_visit_interval_days: float | None = None
    most_recent_visit_date: str | None = None
    previous_discharge_date: str | None = None
    completed_interventions: int = 0
    pending_interventions: int = 0
    total_predictions: int = 0


class ConditionFrequencyItem(BaseModel):
    condition: str
    visit_count: int
    visit_ids: list[str] = Field(default_factory=list)
    first_recorded_date: str | None = None
    latest_recorded_date: str | None = None
    is_recurring: bool = False


class ConditionPatternReport(BaseModel):
    patient_id: str
    distinct_conditions: int
    recurring_conditions_count: int
    conditions: list[ConditionFrequencyItem] = Field(default_factory=list)
    condition_sequence: list[dict] = Field(default_factory=list)
    notice: str


class InterventionGapItem(BaseModel):
    intervention_id: str
    intervention_type: str
    status: str
    outcome: str | None = None
    created_at: str
    completion_date: str | None = None
    gap_category: Literal[
        "pending_before_subsequent_visit",
        "completed_before_subsequent_visit",
        "assigned_before_subsequent_visit",
        "missing_outcome",
        "active_or_pending",
        "completed_with_outcome",
    ]
    subsequent_visit_id: str | None = None
    subsequent_visit_date: str | None = None
    observation: str


class InterventionGapReport(BaseModel):
    patient_id: str
    total_interventions: int
    pending_count: int
    completed_count: int
    missing_outcome_count: int
    pending_before_subsequent_visit_count: int
    completed_before_subsequent_visit_count: int
    gaps: list[InterventionGapItem] = Field(default_factory=list)
    notice: str


class PredictionHistoryItem(BaseModel):
    prediction_id: str
    visit_id: str | None = None
    probability: float
    risk_category: str
    risk_change_from_previous: str | None = None
    model_name: str
    model_version: str
    created_at: str


class PredictionHistoryReport(BaseModel):
    patient_id: str
    total_predictions: int
    latest_probability: float | None = None
    latest_risk_category: str | None = None
    previous_probability: float | None = None
    risk_category_changes: int = 0
    items: list[PredictionHistoryItem] = Field(default_factory=list)
    notice: str


class JourneyEvent(BaseModel):
    event_type: str
    title: str
    description: str
    timestamp: str
    source_collection: str
    record_id: str | None = None
    visit_id: str | None = None


class PatternObservation(BaseModel):
    pattern_type: str
    description: str
    supporting_event_count: int
    relevant_visit_ids: list[str] = Field(default_factory=list)
    relevant_dates: list[str] = Field(default_factory=list)
    calculation_method: str
    evidence_limitations: str


class VisitReadmissionDetail(BaseModel):
    visit_id: str
    visit_number: int
    visit_date: str
    discharge_date: str | None = None
    admission_status: str
    disease_type: str | None = None
    department: str | None = None
    days_since_previous_visit: int | None = None
    days_since_previous_discharge: int | None = None
    readmission_classification: ReadmissionClassification
    classification_reason: str


class RepeatVisitIntelligenceResponse(BaseModel):
    patient_id: str
    patient_name: str | None = None
    readmission_window_days: int = 30
    statistics: RepeatVisitStatistics
    visit_classifications: list[VisitReadmissionDetail] = Field(default_factory=list)
    condition_patterns: ConditionPatternReport
    intervention_gaps: InterventionGapReport
    prediction_history: PredictionHistoryReport
    journey_timeline: list[JourneyEvent] = Field(default_factory=list)
    pattern_observations: list[PatternObservation] = Field(default_factory=list)
    readmission_definition: str
    synthetic_data: bool = True
    notice: str


class PatientDrilldownRow(BaseModel):
    patient_id: str
    patient_name: str | None = None
    total_visits: int
    subsequent_visits: int
    qualifying_readmissions: int
    latest_visit_date: str | None = None
    most_common_condition: str | None = None
    pending_before_subsequent_visit: int = 0
    missing_outcome_interventions: int = 0
    latest_risk_probability: float | None = None


class RepeatVisitAnalyticsOverviewResponse(BaseModel):
    readmission_window_days: int = 30
    patients_with_visits: int = 0
    patients_with_multiple_visits: int = 0
    total_visits_in_scope: int = 0
    total_subsequent_visits: int = 0
    confirmed_qualifying_readmissions: int = 0
    undetermined_encounters: int = 0
    patients_with_pending_intervention_gaps: int = 0
    visit_frequency_distribution: list[dict] = Field(default_factory=list)
    repeated_conditions: list[dict] = Field(default_factory=list)
    intervention_gap_breakdown: list[dict] = Field(default_factory=list)
    visit_trends_by_month: list[dict] = Field(default_factory=list)
    readmission_timeline_buckets: list[dict] = Field(default_factory=list)
    denominator_definitions: dict[str, str] = Field(default_factory=dict)
    total_matching_patients: int = 0
    limit: int = 50
    skip: int = 0
    patients: list[PatientDrilldownRow] = Field(default_factory=list)
    synthetic_data: bool = True
    notice: str
