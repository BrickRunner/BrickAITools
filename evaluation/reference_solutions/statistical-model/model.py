"""Narrow fixture reference for verifier smoke testing."""


def predict_churn(train_rows, test_rows):
    probabilities = []
    for row in test_rows:
        tenure = int(row["tenure_months"]) if row["tenure_months"] else None
        tickets = int(row["support_tickets"])
        high_risk = (tenure is not None and tenure <= 4 and tickets >= 2) or (row["segment"] == "startup" and tickets >= 4)
        probabilities.append(0.85 if high_risk else 0.08)
    return probabilities
