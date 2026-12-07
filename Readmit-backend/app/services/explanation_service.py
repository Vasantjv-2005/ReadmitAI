import numpy as np
import pandas as pd

from app.services.prediction_service import load_model


NUMERIC_FEATURES = [
    "age",
    "prior_admissions_12m",
    "ed_visits_12m",
    "chronic_condition_count",
    "length_of_stay_days",
    "medication_count",
    "follow_up_scheduled",
]

CATEGORICAL_FEATURES = [
    "sex",
    "payer",
    "discharge_disposition",
]

FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES


def explain_prediction(payload: dict) -> dict:
    record = pd.DataFrame([payload], columns=FEATURES)
    calibrated_model = load_model()

    probability = float(calibrated_model.predict_proba(record)[0, 1])
    contributions = {feature: [] for feature in FEATURES}

    calibrated_classifiers = getattr(
        calibrated_model,
        "calibrated_classifiers_",
        None,
    )
    if not calibrated_classifiers:
        raise ValueError("The loaded model has no fitted calibrated classifiers.")

    for calibrated_classifier in calibrated_classifiers:
        estimator = getattr(
            calibrated_classifier,
            "estimator",
            getattr(calibrated_classifier, "base_estimator", None),
        )
        if estimator is None:
            raise ValueError("Could not access a fitted estimator in the calibrated model.")

        preprocessing = estimator.named_steps["preprocessing"]
        classifier = estimator.named_steps["classifier"]

        transformed = preprocessing.transform(record)
        if hasattr(transformed, "toarray"):
            transformed = transformed.toarray()

        feature_names = preprocessing.get_feature_names_out()
        coefficients = classifier.coef_[0]
        row_values = np.asarray(transformed)[0]

        for transformed_name, value, coefficient in zip(
            feature_names,
            row_values,
            coefficients,
        ):
            name = str(transformed_name)
            contribution = float(value * coefficient)

            matched_feature = None
            for feature in NUMERIC_FEATURES:
                if name == f"numeric__{feature}":
                    matched_feature = feature
                    break

            if matched_feature is None:
                for feature in CATEGORICAL_FEATURES:
                    if name.startswith(f"categorical__{feature}_"):
                        matched_feature = feature
                        break

            if matched_feature is not None:
                contributions[matched_feature].append(contribution)

    explanations = []
    for feature in FEATURES:
        values = contributions[feature]
        average_contribution = (
            float(np.mean(values)) if values else 0.0
        )

        if average_contribution > 0.000001:
            direction = "pushes the underlying model score higher"
        elif average_contribution < -0.000001:
            direction = "pushes the underlying model score lower"
        else:
            direction = "little or no directional contribution"

        explanations.append(
            {
                "feature": feature,
                "input_value": payload.get(feature),
                "average_log_odds_contribution": average_contribution,
                "direction": direction,
            }
        )

    explanations.sort(
        key=lambda item: abs(item["average_log_odds_contribution"]),
        reverse=True,
    )

    return {
        "probability": probability,
        "explanations": explanations,
        "explanation_notice": (
            "Directional contributions from the underlying Logistic Regression "
            "models. They are not exact contributions to the calibrated probability "
            "and are not clinical explanations. This model was trained on synthetic data."
        ),
    }