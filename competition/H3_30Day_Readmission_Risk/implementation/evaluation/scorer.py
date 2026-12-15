"""Official H3 evaluator wrapper importing competition evaluate.py directly."""
from __future__ import annotations

import importlib.util
from typing import Any

import pandas as pd

from implementation.config.settings import ID_COL, OFFICIAL_EVALUATE_PATH


def _load_official_eval():
    spec = importlib.util.spec_from_file_location("h3_official_evaluate", OFFICIAL_EVALUATE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load official evaluate.py from {OFFICIAL_EVALUATE_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def score_predictions(
    encounter_ids: pd.Series | list[str],
    risk_scores: Any,
    truth_df: pd.DataFrame,
) -> dict[str, Any]:
    ev = _load_official_eval()
    sub = pd.DataFrame({
        ID_COL: pd.Series(encounter_ids, dtype=str).reset_index(drop=True).str.strip().str.upper(),
        "risk_score": pd.Series(risk_scores, dtype=float).reset_index(drop=True).clip(0.0, 1.0),
    })
    truth = truth_df.copy()
    truth[ID_COL] = truth[ID_COL].astype(str).str.strip().str.upper()
    return ev.score(sub, truth)
