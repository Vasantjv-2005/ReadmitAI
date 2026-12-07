from typing import Literal

from pydantic import BaseModel, Field


class PredictionRequest(BaseModel):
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


class ExplanationResponse(BaseModel):
    probability: float
    explanations: list[dict]
    explanation_notice: str