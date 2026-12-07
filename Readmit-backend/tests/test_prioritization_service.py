import pandas as pd

from app.services import prioritization_service


class DummyModel:
    def predict_proba(self, features):
        # Higher age gives a higher test score.
        scores = features["age"].to_numpy() / 100
        return pd.DataFrame({"no_readmission": 1 - scores, "readmission": scores}).to_numpy()


def test_call_list_uses_latest_seven_days_and_ranks_by_score(monkeypatch):
    records = pd.DataFrame(
        {
            "patient_id": [f"SYN-{i:06d}" for i in range(8)],
            "discharge_date": [
                "2025-12-23",
                "2025-12-24",
                "2025-12-25",
                "2025-12-26",
                "2025-12-27",
                "2025-12-28",
                "2025-12-29",
                "2025-12-30",
            ],
            "age": [99, 20, 30, 40, 50, 60, 70, 80],
            "prior_admissions_12m": [0] * 8,
            "ed_visits_12m": [0] * 8,
            "chronic_condition_count": [0] * 8,
            "length_of_stay_days": [1] * 8,
            "medication_count": [0] * 8,
            "follow_up_scheduled": [1] * 8,
            "sex": ["female"] * 8,
            "payer": ["Medicaid"] * 8,
            "discharge_disposition": ["home"] * 8,
        }
    )

    monkeypatch.setattr(
        prioritization_service,
        "load_discharge_records",
        lambda: records,
    )
    monkeypatch.setattr(
        prioritization_service,
        "load_model",
        lambda: DummyModel(),
    )

    result = prioritization_service.build_call_list()

    assert result.total_records_scored == 7
    assert result.synthetic_data is True
    assert len(result.items) == min(50, 7)

    # The Dec 23 record is outside the window; Dec 30 has the highest score.
    assert all(item.discharge_date >= "2025-12-24" for item in result.items)
    assert result.items[0].patient_id == "SYN-000007"