# ReadmitAI Evaluation Reports

These reports were generated using synthetic data and a model trained on synthetic labels. They are for demonstration and development only.

## `model_evaluation.csv`

Contains held-out test-set metrics:

- `test_records`: number of records in the test split.
- `synthetic_positive_rate`: proportion labeled as readmitted in the synthetic test split.
- `average_precision`: area under the precision-recall curve.
- `roc_auc`: area under the ROC curve.
- `brier_score`: mean squared error of predicted probabilities against binary labels; lower is better.
- `recall_at_0_5_threshold`: proportion of positive test labels identified using a probability threshold of 0.5.
- `threshold`: probability cutoff used for the reported recall.

## `fairness_audit.csv`

Compares record counts, observed synthetic readmission rates, and average predicted risks across the audited `sex` and `payer` groups.

These are descriptive comparisons. They do not establish that the model is fair or unfair.

## Important limitations

- The records and outcome labels are synthetic.
- Metrics do not establish real-world or clinical performance.
- The audit does not establish clinical or real-world fairness.
- The model is not validated for patient-care decisions.
- Do not use these reports to make clinical decisions or claim that readmissions were prevented.