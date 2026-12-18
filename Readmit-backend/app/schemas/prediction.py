from typing import Literal

from pydantic import BaseModel, Field


class PredictionRequest(BaseModel):
    patient_id: str | None = Field(
        default=None,
        max_length=64,
        description="Optional synthetic patient_id to link this prediction in MongoDB.",
    )
    visit_id: str | None = Field(
        default=None,
        max_length=64,
        description="Optional synthetic visit_id to associate this prediction with a specific hospital visit.",
    )
    patient_name: str | None = Field(
        default=None,
        max_length=100,
        description="Optional synthetic/demo label only; do not enter real patient names.",
    )
    patient_photo: str | None = Field(
        default=None,
        max_length=2_000_000,
        description="Optional synthetic/demo avatar image data URL.",
    )
    disease_type: str | None = Field(
        default=None,
        max_length=100,
        description="Optional synthetic condition/disease category for workflow tracking.",
    )
    primary_phone: str | None = Field(
        default=None,
        max_length=32,
        description="Optional contact mobile number for the patient record.",
    )
    alternate_phone: str | None = Field(
        default=None,
        max_length=32,
        description="Optional alternate contact phone number for the patient record.",
    )
    age: int = Field(ge=0, le=120)
    sex: Literal["female", "male"]
    payer: Literal["Medicaid", "Medicare", "Other", "Private", "Self-pay"]
    prior_admissions_12m: int = Field(ge=0)
    ed_visits_12m: int = Field(ge=0)
    chronic_condition_count: int = Field(ge=0)
    length_of_stay_days: int = Field(ge=1)
    medication_count: int = Field(ge=0)
    discharge_disposition: Literal[
        "home",
        "home_health",
        "other",
        "rehab",
        "skilled_nursing",
    ]
    follow_up_scheduled: int = Field(ge=0, le=1)


class PredictionResponse(BaseModel):
    probability: float
    model: str
    data_notice: str
    patient_id: str | None = None


class ExplanationResponse(BaseModel):
    probability: float
    explanations: list[dict]
    explanation_notice: str