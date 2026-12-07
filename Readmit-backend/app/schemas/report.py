from pydantic import BaseModel


class ModelEvaluationReport(BaseModel):
    test_records: int
    synthetic_positive_rate: float
    average_precision: float
    roc_auc: float
    brier_score: float
    recall_at_0_5_threshold: float
    threshold: float
    data_type: str
    notice: str


class FairnessAuditGroup(BaseModel):
    audited_attribute: str
    group: str
    records: int
    observed_readmission_rate: float
    average_predicted_risk: float


class FairnessAuditReport(BaseModel):
    synthetic_data: bool = True
    notice: str
    groups: list[FairnessAuditGroup]
