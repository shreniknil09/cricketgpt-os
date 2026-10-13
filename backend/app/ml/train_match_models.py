from pathlib import Path

import numpy as np
import pandas as pd

from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier, HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    roc_auc_score,
    log_loss,
    brier_score_loss,
    confusion_matrix,
    classification_report,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


DATA_PATH = Path("app/data/ml/match_level_features_v1.csv")


def evaluate_model(name, model, X_train, y_train, X_test, y_test):
    model.fit(X_train, y_train)

    predictions = model.predict(X_test)
    probabilities = model.predict_proba(X_test)[:, 1]

    return {
        "name": name,
        "model": model,
        "accuracy": accuracy_score(y_test, predictions),
        "balanced_accuracy": balanced_accuracy_score(y_test, predictions),
        "roc_auc": roc_auc_score(y_test, probabilities),
        "log_loss": log_loss(y_test, probabilities, labels=[0, 1]),
        "brier": brier_score_loss(y_test, probabilities),
        "predictions": predictions,
        "probabilities": probabilities,
    }


def main():
    if not DATA_PATH.exists():
        raise FileNotFoundError(f"Dataset not found: {DATA_PATH}")

    df = pd.read_csv(DATA_PATH)
    df["match_date"] = pd.to_datetime(df["match_date"], errors="raise")

    target = "team_a_win"
    metadata = {"match_id", "match_date", "team_a", "team_b", target}

    # Use only symmetric team-difference features.
    feature_cols = [
        c for c in df.columns
        if c.startswith("diff_mean_") or c.startswith("diff_sum_")
    ]

    if not feature_cols:
        raise ValueError("No diff_mean_ or diff_sum_ features found.")

    if set(feature_cols) & metadata:
        raise ValueError("Metadata or target included in feature columns.")

    if df[target].isna().any():
        raise ValueError("Target contains missing values.")

    if not set(df[target].unique()).issubset({0, 1}):
        raise ValueError("Target must contain only 0 and 1.")

    X = df[feature_cols].apply(pd.to_numeric, errors="raise")
    y = df[target].astype(int)

    if not np.isfinite(X.to_numpy(dtype=float)).all():
        raise ValueError("Non-finite model features found.")

    # Chronological split by DISTINCT DATES, so a date is never split.
    unique_dates = np.array(sorted(df["match_date"].dt.normalize().unique()))

    split_idx = int(len(unique_dates) * 0.80)
    if split_idx <= 0 or split_idx >= len(unique_dates):
        raise ValueError("Not enough distinct dates for an 80/20 split.")

    cutoff = pd.Timestamp(unique_dates[split_idx])

    train_mask = df["match_date"].dt.normalize() < cutoff
    test_mask = ~train_mask

    X_train, X_test = X.loc[train_mask], X.loc[test_mask]
    y_train, y_test = y.loc[train_mask], y.loc[test_mask]

    train_dates = set(df.loc[train_mask, "match_date"].dt.normalize())
    test_dates = set(df.loc[test_mask, "match_date"].dt.normalize())
    train_ids = set(df.loc[train_mask, "match_id"])
    test_ids = set(df.loc[test_mask, "match_id"])

    assert train_dates.isdisjoint(test_dates), "Date overlap detected."
    assert train_ids.isdisjoint(test_ids), "Match overlap detected."
    assert y_train.nunique() == 2, "Training target has only one class."
    assert y_test.nunique() == 2, "Test target has only one class."

    print("=" * 72)
    print("CHRONOLOGICAL MATCH-LEVEL MODEL EVALUATION")
    print("=" * 72)
    print(f"Total matches: {len(df)}")
    print(f"Distinct dates: {len(unique_dates)}")
    print(f"Features: {len(feature_cols)}")
    print(f"Train matches: {len(X_train)}")
    print(f"Test matches: {len(X_test)}")
    print(f"Train date range: {df.loc[train_mask, 'match_date'].min().date()} "
          f"to {df.loc[train_mask, 'match_date'].max().date()}")
    print(f"Test date range: {df.loc[test_mask, 'match_date'].min().date()} "
          f"to {df.loc[test_mask, 'match_date'].max().date()}")
    print(f"Test cutoff: {cutoff.date()}")
    print("Date overlap: 0")
    print("Match overlap: 0")
    print("\nTrain target distribution:")
    print(y_train.value_counts().sort_index().to_string())
    print("\nTest target distribution:")
    print(y_test.value_counts().sort_index().to_string())

    models = [
        (
            "Majority baseline",
            DummyClassifier(strategy="most_frequent"),
        ),
        (
            "Logistic Regression",
            Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("model", LogisticRegression(
                    max_iter=3000,
                    class_weight="balanced",
                    random_state=42,
                )),
            ]),
        ),
        (
            "Random Forest",
            Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("model", RandomForestClassifier(
                    n_estimators=400,
                    min_samples_leaf=5,
                    class_weight="balanced",
                    random_state=42,
                    n_jobs=-1,
                )),
            ]),
        ),
        (
            "Hist Gradient Boosting",
            Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("model", HistGradientBoostingClassifier(
                    max_iter=200,
                    learning_rate=0.05,
                    max_leaf_nodes=15,
                    l2_regularization=1.0,
                    random_state=42,
                )),
            ]),
        ),
    ]

    results = []
    for name, model in models:
        result = evaluate_model(
            name, model, X_train, y_train, X_test, y_test
        )
        results.append(result)

    metrics = pd.DataFrame([
        {
            "Model": r["name"],
            "Accuracy": r["accuracy"],
            "Balanced accuracy": r["balanced_accuracy"],
            "ROC-AUC": r["roc_auc"],
            "Log loss": r["log_loss"],
            "Brier score": r["brier"],
        }
        for r in results
    ])

    print("\n" + "=" * 72)
    print("HELD-OUT TEST RESULTS")
    print("=" * 72)
    print(metrics.to_string(
        index=False,
        formatters={
            "Accuracy": "{:.4f}".format,
            "Balanced accuracy": "{:.4f}".format,
            "ROC-AUC": "{:.4f}".format,
            "Log loss": "{:.4f}".format,
            "Brier score": "{:.4f}".format,
        },
    ))

    # Detailed report for the best model by ROC-AUC.
    best = max(results, key=lambda r: r["roc_auc"])
    print("\n" + "=" * 72)
    print(f"BEST ROC-AUC MODEL: {best['name']}")
    print("=" * 72)
    print("Confusion matrix (rows=actual, columns=predicted):")
    print(confusion_matrix(y_test, best["predictions"], labels=[0, 1]))
    print("\nClassification report:")
    print(classification_report(
        y_test,
        best["predictions"],
        labels=[0, 1],
        target_names=["Team A loses", "Team A wins"],
        zero_division=0,
    ))

    output_path = Path("app/data/ml/match_model_comparison_v1.csv")
    metrics.to_csv(output_path, index=False)

    print(f"\nMetrics saved to: {output_path.resolve()}")
    print("\nNOTE: This is a first chronological holdout, not proof of")
    print("production readiness. Feature leakage and calibration still")
    print("need review before deploying predictions.")


if __name__ == "__main__":
    main()
