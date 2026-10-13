from pathlib import Path

import numpy as np
import pandas as pd

from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    roc_auc_score,
    log_loss,
    brier_score_loss,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


DATA_PATH = Path("app/data/ml/match_level_features_v1.csv")
OUTPUT_DIR = Path("app/data/ml")
INITIAL_TRAIN_FRACTION = 0.60
TEST_WINDOWS = 4


def make_models():
    return {
        "Prior baseline": DummyClassifier(strategy="prior"),
        "Logistic Regression": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("model", LogisticRegression(
                max_iter=3000,
                class_weight="balanced",
                random_state=42,
            )),
        ]),
        "Random Forest": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("model", RandomForestClassifier(
                n_estimators=400,
                min_samples_leaf=5,
                class_weight="balanced",
                random_state=42,
                n_jobs=-1,
            )),
        ]),
    }


def get_metrics(y_true, predictions, probabilities):
    return {
        "accuracy": accuracy_score(y_true, predictions),
        "balanced_accuracy": balanced_accuracy_score(
            y_true, predictions
        ),
        "roc_auc": roc_auc_score(y_true, probabilities),
        "log_loss": log_loss(y_true, probabilities, labels=[0, 1]),
        "brier_score": brier_score_loss(y_true, probabilities),
    }


def main():
    if not DATA_PATH.exists():
        raise FileNotFoundError(f"Dataset not found: {DATA_PATH}")

    df = pd.read_csv(DATA_PATH)
    df["match_date"] = pd.to_datetime(
        df["match_date"], errors="raise"
    ).dt.normalize()

    target = "team_a_win"
    feature_cols = [
        c for c in df.columns
        if c.startswith("diff_mean_") or c.startswith("diff_sum_")
    ]

    if not feature_cols:
        raise ValueError("No historical difference features found.")

    if df["match_id"].duplicated().any():
        raise ValueError("Duplicate match IDs found.")

    if df[target].isna().any():
        raise ValueError("Missing target labels found.")

    X = df[feature_cols].apply(pd.to_numeric, errors="raise")
    y = df[target].astype(int)

    if not np.isfinite(X.to_numpy(dtype=float)).all():
        raise ValueError("Non-finite features found.")

    dates = np.array(sorted(df["match_date"].unique()))
    initial_end = int(len(dates) * INITIAL_TRAIN_FRACTION)

    if initial_end < 2 or initial_end >= len(dates):
        raise ValueError("Insufficient dates for walk-forward evaluation.")

    remaining_dates = dates[initial_end:]
    windows = [
        block for block in np.array_split(
            remaining_dates, TEST_WINDOWS
        ) if len(block)
    ]

    results = []
    pooled = {
        name: {"y": [], "pred": [], "prob": []}
        for name in make_models()
    }

    print("=" * 76)
    print("WALK-FORWARD MATCH-LEVEL EVALUATION")
    print("=" * 76)
    print(f"Total matches: {len(df)}")
    print(f"Distinct dates: {len(dates)}")
    print(f"Features: {len(feature_cols)}")
    print(f"Initial training dates: {initial_end}")
    print(f"Future test windows: {len(windows)}")

    for fold, block in enumerate(windows, start=1):
        first_test_date = pd.Timestamp(block[0])
        last_test_date = pd.Timestamp(block[-1])

        train_mask = df["match_date"] < first_test_date
        test_mask = df["match_date"].isin(block)

        X_train, X_test = X.loc[train_mask], X.loc[test_mask]
        y_train, y_test = y.loc[train_mask], y.loc[test_mask]

        train_ids = set(df.loc[train_mask, "match_id"])
        test_ids = set(df.loc[test_mask, "match_id"])
        train_dates = set(df.loc[train_mask, "match_date"])
        test_dates = set(df.loc[test_mask, "match_date"])

        assert train_ids.isdisjoint(test_ids)
        assert train_dates.isdisjoint(test_dates)

        if y_train.nunique() != 2 or y_test.nunique() != 2:
            raise ValueError(f"Fold {fold} does not contain both classes.")

        print("\n" + "-" * 76)
        print(
            f"FOLD {fold}: Train {len(X_train)} matches; "
            f"test {len(X_test)} matches"
        )
        print(
            f"Train ends {df.loc[train_mask, 'match_date'].max().date()} | "
            f"Test {first_test_date.date()} to {last_test_date.date()}"
        )

        for name, model in make_models().items():
            model.fit(X_train, y_train)
            predictions = model.predict(X_test)
            probabilities = model.predict_proba(X_test)[:, 1]
            metrics = get_metrics(y_test, predictions, probabilities)

            results.append({
                "fold": fold,
                "model": name,
                "train_matches": len(X_train),
                "test_matches": len(X_test),
                "test_start": first_test_date.date().isoformat(),
                "test_end": last_test_date.date().isoformat(),
                **metrics,
            })

            pooled[name]["y"].extend(y_test.tolist())
            pooled[name]["pred"].extend(predictions.tolist())
            pooled[name]["prob"].extend(probabilities.tolist())

            print(
                f"{name:23} "
                f"Acc={metrics['accuracy']:.3f}  "
                f"BalAcc={metrics['balanced_accuracy']:.3f}  "
                f"AUC={metrics['roc_auc']:.3f}  "
                f"LogLoss={metrics['log_loss']:.3f}  "
                f"Brier={metrics['brier_score']:.3f}"
            )

    results_df = pd.DataFrame(results)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    fold_path = OUTPUT_DIR / "walk_forward_fold_results_v1.csv"
    results_df.to_csv(fold_path, index=False)

    metric_cols = [
        "accuracy", "balanced_accuracy", "roc_auc",
        "log_loss", "brier_score",
    ]

    print("\n" + "=" * 76)
    print("AVERAGE ACROSS TEST WINDOWS (MEAN ? STANDARD DEVIATION)")
    print("=" * 76)

    summary = results_df.groupby("model")[metric_cols].agg(["mean", "std"])
    print(summary.round(4).to_string())

    pooled_rows = []
    for name, values in pooled.items():
        metrics = get_metrics(
            values["y"], values["pred"], values["prob"]
        )
        pooled_rows.append({"model": name, **metrics})

    pooled_df = pd.DataFrame(pooled_rows)
    pooled_path = OUTPUT_DIR / "walk_forward_pooled_results_v1.csv"
    pooled_df.to_csv(pooled_path, index=False)

    print("\nPOOLED RESULTS ACROSS ALL FUTURE TEST MATCHES")
    print(pooled_df.round(4).to_string(index=False))
    print(f"\nFold results: {fold_path.resolve()}")
    print(f"Pooled results: {pooled_path.resolve()}")
    print("Walk-forward evaluation complete.")


if __name__ == "__main__":
    main()
