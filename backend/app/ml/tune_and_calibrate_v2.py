from pathlib import Path

import numpy as np
import pandas as pd

from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    brier_score_loss,
    log_loss,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


DATA_PATH = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "ml"
    / "match_level_features_v1.csv"
)
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "ml"
INITIAL_TRAIN_FRACTION = 0.60
TEST_WINDOWS = 4


def get_mean_diff_features(df: pd.DataFrame) -> list[str]:
    """Select only the 39 non-redundant diff_mean_* features."""
    return [c for c in df.columns if c.startswith("diff_mean_")]


def make_base_models() -> dict:
    return {
        "Prior baseline": DummyClassifier(strategy="prior"),
        "LogReg (C=1.0, 39 mean)": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("model", LogisticRegression(C=1.0, max_iter=3000, class_weight="balanced", random_state=42)),
        ]),
        "LogReg Tuned (C=0.05)": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("model", LogisticRegression(C=0.05, max_iter=3000, class_weight="balanced", random_state=42)),
        ]),
        "LogReg Tuned (C=0.01)": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("model", LogisticRegression(C=0.01, max_iter=3000, class_weight="balanced", random_state=42)),
        ]),
        "Random Forest Tuned": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("model", RandomForestClassifier(
                n_estimators=500,
                max_depth=6,
                min_samples_leaf=10,
                class_weight="balanced",
                random_state=42,
                n_jobs=-1,
            )),
        ]),
        "HistGB Tuned": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("model", HistGradientBoostingClassifier(
                max_iter=150,
                learning_rate=0.03,
                max_depth=3,
                l2_regularization=2.0,
                random_state=42,
            )),
        ]),
    }


def fit_predict_calibrated_logreg(X_train: pd.DataFrame, y_train: pd.Series, X_test: pd.DataFrame):
    """Fit LogReg (C=0.05) on the first 80% of X_train and calibrate on the last 20%."""
    split_idx = int(len(X_train) * 0.80)
    X_sub, y_sub = X_train.iloc[:split_idx], y_train.iloc[:split_idx]
    X_cal, y_cal = X_train.iloc[split_idx:], y_train.iloc[split_idx:]

    base = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler()),
        ("model", LogisticRegression(C=0.05, max_iter=3000, class_weight="balanced", random_state=42)),
    ])
    base.fit(X_sub, y_sub)

    cal_probs = base.predict_proba(X_cal)[:, 1].reshape(-1, 1)
    calibrator = LogisticRegression(max_iter=1000)
    calibrator.fit(cal_probs, y_cal)

    test_raw_probs = base.predict_proba(X_test)[:, 1].reshape(-1, 1)
    probs = calibrator.predict_proba(test_raw_probs)[:, 1]
    preds = (probs >= 0.5).astype(int)
    return preds, probs


def get_metrics(y_true, predictions, probabilities) -> dict:
    return {
        "accuracy": accuracy_score(y_true, predictions),
        "balanced_accuracy": balanced_accuracy_score(y_true, predictions),
        "roc_auc": roc_auc_score(y_true, probabilities),
        "log_loss": log_loss(y_true, probabilities, labels=[0, 1]),
        "brier_score": brier_score_loss(y_true, probabilities),
    }


def main():
    if not DATA_PATH.exists():
        raise FileNotFoundError(f"Dataset not found: {DATA_PATH}")

    df = pd.read_csv(DATA_PATH)
    df["match_date"] = pd.to_datetime(df["match_date"], errors="raise").dt.normalize()
    df = df.sort_values(["match_date", "match_id"]).reset_index(drop=True)

    feature_cols = get_mean_diff_features(df)
    X = df[feature_cols].apply(pd.to_numeric, errors="raise")
    y = df["team_a_win"].astype(int)

    dates = np.array(sorted(df["match_date"].unique()))
    initial_end = int(len(dates) * INITIAL_TRAIN_FRACTION)
    windows = [b for b in np.array_split(dates[initial_end:], TEST_WINDOWS) if len(b)]

    model_names = list(make_base_models().keys()) + ["LogReg Tuned + Calibrated"]
    pooled = {name: {"y": [], "pred": [], "prob": []} for name in model_names}

    for fold, block in enumerate(windows, start=1):
        first_test_date = pd.Timestamp(block[0])
        train_mask = df["match_date"] < first_test_date
        test_mask = df["match_date"].isin(block)

        X_train, X_test = X.loc[train_mask], X.loc[test_mask]
        y_train, y_test = y.loc[train_mask], y.loc[test_mask]

        for name, model in make_base_models().items():
            model.fit(X_train, y_train)
            preds = model.predict(X_test)
            probs = model.predict_proba(X_test)[:, 1]
            pooled[name]["y"].extend(y_test.tolist())
            pooled[name]["pred"].extend(preds.tolist())
            pooled[name]["prob"].extend(probs.tolist())

        cal_preds, cal_probs = fit_predict_calibrated_logreg(X_train, y_train, X_test)
        pooled["LogReg Tuned + Calibrated"]["y"].extend(y_test.tolist())
        pooled["LogReg Tuned + Calibrated"]["pred"].extend(cal_preds.tolist())
        pooled["LogReg Tuned + Calibrated"]["prob"].extend(cal_probs.tolist())

    rows = [
        {"model": name, **get_metrics(vals["y"], vals["pred"], vals["prob"])}
        for name, vals in pooled.items()
    ]
    summary_df = pd.DataFrame(rows).sort_values("roc_auc", ascending=False)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUTPUT_DIR / "walk_forward_v2_comparison.csv"
    summary_df.to_csv(out_path, index=False)

    print("=" * 76)
    print("STAGE 4 POOLED WALK-FORWARD COMPARISON (39 diff_mean_* FEATURES)")
    print("=" * 76)
    print(summary_df.round(4).to_string(index=False))

    # Inspect top 10 features using tuned Logistic Regression on all data
    insp_model = make_base_models()["LogReg Tuned (C=0.05)"]
    insp_model.fit(X, y)
    coefs = pd.Series(
        np.abs(insp_model.named_steps["model"].coef_[0]),
        index=feature_cols,
    ).sort_values(ascending=False)

    print("\nTOP 10 FEATURES BY |COEFFICIENT| (LogReg C=0.05):")
    for feat, val in coefs.head(10).items():
        print(f"  {feat}: {val:.4f}")

    print(f"\nSaved comparison to: {out_path}")


if __name__ == "__main__":
    main()
