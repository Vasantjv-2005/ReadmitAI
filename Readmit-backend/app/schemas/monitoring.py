from datetime import datetime

from pydantic import BaseModel


class ScoreSummary(BaseModel):
    min_probability: float | None = None
    max_probability: float | None = None
    mean_probability: float | None = None


class ScoreBin(BaseModel):
    label: str
    lower_bound: float
    upper_bound: float
    count: int


class ModelVersionCount(BaseModel):
    model_name: str
    model_version: str
    count: int


class DailyMonitoringPoint(BaseModel):
    date: str
    prediction_count: int
    mean_probability: float | None = None
    warning_count: int


class MonitoringSummaryResponse(BaseModel):
    start_date: str
    end_date: str
    model_name_filter: str | None = None
    total_predictions: int
    prediction_failures: int
    validation_failures: int
    data_quality_warning_counts: dict[str, int]
    score_summary: ScoreSummary
    score_bins: list[ScoreBin]
    models: list[ModelVersionCount]
    daily_series: list[DailyMonitoringPoint]
    synthetic_data: bool = True
    notice: str


class MonitoringPredictionItem(BaseModel):
    id: str
    probability: float
    model_name: str
    model_version: str
    model_data_origin: str
    data_quality_warnings: list[str]
    created_at: datetime


class MonitoringPredictionsPage(BaseModel):
    total: int
    limit: int
    skip: int
    synthetic_data: bool = True
    notice: str
    items: list[MonitoringPredictionItem]
