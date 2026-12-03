from math import ceil
from pathlib import Path


import pandas as pd
import joblib
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score


project_dir = Path(__file__).resolve().parents[1]
transactions = pd.read_csv(project_dir / "data" / "creditcard.csv")
transactions = transactions.sort_values("Time", kind="stable")

train_end = int(len(transactions) * 0.60)
validation_end = int(len(transactions) * 0.80)

train = transactions.iloc[:train_end]
validation = transactions.iloc[train_end:validation_end]
test = transactions.iloc[validation_end:]

print(f"Training rows: {len(train):,}")
print(f"Validation rows: {len(validation):,}")
print(f"Test rows: {len(test):,}")
features = [f"V{i}" for i in range(1, 29)] + ["Amount"]

model = IsolationForest(
    n_estimators=100,
    max_samples=4096,
    random_state=42,
)

model.fit(train[features])
print(f"Model trained on {len(train):,} transactions.")
validation_scores = -model.score_samples(validation[features])
average_precision = average_precision_score(
    validation["Class"], validation_scores
)

print(f"Validation fraud cases: {int(validation['Class'].sum())}")
print(f"Validation average precision: {average_precision:.4f}")
is_fraud = validation["Class"].to_numpy() == 1
fraud_scores = sorted(validation_scores[is_fraud], reverse=True)

target_recall = 0.84
required_fraud_count = ceil(target_recall * len(fraud_scores))
alert_threshold = fraud_scores[required_fraud_count - 1]

alerts = validation_scores >= alert_threshold
true_positives = int((alerts & is_fraud).sum())
false_positives = int((alerts & ~is_fraud).sum())

print(f"Alert threshold: {alert_threshold:.6f}")
print(f"Validation recall: {true_positives / len(fraud_scores):.2%}")
print(f"Fraud cases caught: {true_positives} of {len(fraud_scores)}")
print(f"False-positive alerts: {false_positives:,}")

print("\nValidation comparison")

for sample_size in (256, 1024, 4096):
    candidate = IsolationForest(
        n_estimators=100,
        max_samples=sample_size,
        random_state=42,
    )
    candidate.fit(train[features])
    scores = -candidate.score_samples(validation[features])

    candidate_fraud_scores = sorted(scores[is_fraud], reverse=True)
    threshold = candidate_fraud_scores[required_fraud_count - 1]
    candidate_alerts = scores >= threshold

    recall = int((candidate_alerts & is_fraud).sum()) / len(fraud_scores)
    false_alerts = int((candidate_alerts & ~is_fraud).sum())
    ap = average_precision_score(is_fraud, scores)

    print(
        f"max_samples={sample_size:>4} | "
        f"AP={ap:.4f} | recall={recall:.2%} | "
        f"false positives={false_alerts:,}"
    )
    test_scores = -model.score_samples(test[features])
test_is_fraud = test["Class"].to_numpy() == 1
test_alerts = test_scores >= alert_threshold

test_fraud_count = int(test_is_fraud.sum())
test_true_positives = int((test_alerts & test_is_fraud).sum())
test_false_positives = int((test_alerts & ~test_is_fraud).sum())
test_ap = average_precision_score(test_is_fraud, test_scores)

print(f"\nTest average precision: {test_ap:.4f}")
print(f"Test recall: {test_true_positives / test_fraud_count:.2%}")
print(f"Test fraud cases caught: {test_true_positives} of {test_fraud_count}")
print(f"Test false-positive alerts: {test_false_positives:,}")

artifact_dir = project_dir / "artifacts"
artifact_dir.mkdir(exist_ok=True)

model_path = artifact_dir / "isolation_forest.joblib"
joblib.dump(
    {
        "model": model,
        "features": features,
        "alert_threshold": float(alert_threshold),
        "model_version": "isolation-forest-v1",
    },
    model_path,
)

print(f"\nSaved model to {model_path}")

validation_amounts = validation["Amount"].to_numpy()
chosen_floor = None
best_false_positives = false_positives

for floor in (1, 5, 10, 25, 50, 100):
    rule_alerts = alerts & (validation_amounts >= floor)
    fraud_caught = int((rule_alerts & is_fraud).sum())
    false_alerts = int((rule_alerts & ~is_fraud).sum())

    if fraud_caught == true_positives and false_alerts < best_false_positives:
        chosen_floor = floor
        best_false_positives = false_alerts

print(f"\nSelected minimum amount: {chosen_floor}")
print(
    f"Validation false positives: "
    f"{false_positives:,} -> {best_false_positives:,}"
)

test_rule_alerts = test_alerts
if chosen_floor is not None:
    test_amounts = test["Amount"].to_numpy()
    test_rule_alerts = test_alerts & (test_amounts >= chosen_floor)

rule_fraud_caught = int((test_rule_alerts & test_is_fraud).sum())
rule_false_positives = int((test_rule_alerts & ~test_is_fraud).sum())
reduction = (test_false_positives - rule_false_positives) / test_false_positives

print(
    f"Test fraud cases caught: "
    f"{test_true_positives} -> {rule_fraud_caught} of {test_fraud_count}"
)
print(f"Test false positives: {test_false_positives:,} -> {rule_false_positives:,}")
print(f"Test false-positive reduction: {reduction:.2%}")