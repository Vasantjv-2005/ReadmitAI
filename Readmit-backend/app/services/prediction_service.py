from functools import lru_cache

import joblib
import pandas as pd

from app.core.config import settings
from app.schemas.prediction import PredictionRequest


MODEL_NAME = "readmission_model_calibrated"
MODEL_VERSION = "1.0.0"
MODEL_FILENAME = "readmission_model_calibrated.joblib"


@lru_cache(maxsize=1)
def load_model():
    model_path = settings.model_dir / MODEL_FILENAME

    if not model_path.is_file():
        raise FileNotFoundError(f"Model file not found: {model_path}")

    return joblib.load(model_path)


def predict_readmission(payload: PredictionRequest) -> float:
    data = payload.model_dump(exclude={"patient_id", "patient_name", "disease_type"})
    record = pd.DataFrame([data])
    probability = load_model().predict_proba(record)[0, 1]
    return float(probability)