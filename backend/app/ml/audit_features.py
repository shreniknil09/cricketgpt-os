from pathlib import Path
import numpy as np
import pandas as pd


DEFAULT_DATASET_PATH = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "ml"
    / "match_level_features_v1.csv"
)


def run_feature_audit(df: pd.DataFrame) -> dict:
    """Audit match-level features for math, leakage signals, and redundancy."""
    metadata = {"match_id", "match_date", "team_a", "team_b", "team_a_win"}
    missing_meta = metadata - set(df.columns)
    if missing_meta:
        raise ValueError(f"Missing metadata columns: {sorted(missing_meta)}")

    diff_cols = [
        c for c in df.columns
        if c.startswith("diff_mean_") or c.startswith("diff_sum_")
    ]
    if not diff_cols:
        raise ValueError("No diff_mean_ or diff_sum_ columns found.")

    # 1. Check alphabetical team ordering (prevents slot bias)
    bad_order = int((df["team_a"] >= df["team_b"]).sum())

    # 2. Check diff == team_a - team_b math
    math_mismatches = []
    for col in diff_cols:
        if col.startswith("diff_mean_"):
            base = col[len("diff_mean_"):]
            a_col, b_col = f"team_a_mean_{base}", f"team_b_mean_{base}"
        else:
            base = col[len("diff_sum_"):]
            a_col, b_col = f"team_a_sum_{base}", f"team_b_sum_{base}"

        if a_col not in df.columns or b_col not in df.columns:
            math_mismatches.append(col)
            continue

        if not np.allclose(df[col], df[a_col] - df[b_col], atol=1e-9):
            math_mismatches.append(col)

    # 3. Check zero-variance and sparse (>90% zero) features
    X = df[diff_cols].astype(float)
    stds = X.std()
    zero_var_cols = stds[stds == 0].index.tolist()
    sparse_cols = [
        c for c in diff_cols
        if (X[c] == 0).mean() > 0.90
    ]

    # 4. Check correlation with target (leakage red flag if |r| > 0.50)
    y = df["team_a_win"].astype(float)
    target_corrs = (
        X.apply(lambda s: s.corr(y) if s.std() > 0 else 0.0)
        .abs()
        .sort_values(ascending=False)
    )
    high_target_corr = target_corrs[target_corrs > 0.50].to_dict()

    # 5. Check highly redundant feature pairs (|r| > 0.95)
    corr_matrix = X.corr().abs()
    redundant_pairs = []
    cols = corr_matrix.columns.tolist()
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            val = corr_matrix.iloc[i, j]
            if pd.notna(val) and val > 0.95:
                redundant_pairs.append((cols[i], cols[j], round(float(val), 4)))

    return {
        "rows": len(df),
        "diff_feature_count": len(diff_cols),
        "missing_cells": int(X.isna().sum().sum()),
        "non_finite_cells": int((~np.isfinite(X.to_numpy())).sum()),
        "team_order_violations": bad_order,
        "math_mismatches": math_mismatches,
        "zero_variance_cols": zero_var_cols,
        "sparse_cols": sparse_cols,
        "high_target_corr": high_target_corr,
        "top_5_target_corrs": {
            k: round(float(v), 4)
            for k, v in target_corrs.head(5).items()
        },
        "redundant_pair_count": len(redundant_pairs),
        "redundant_pairs_sample": redundant_pairs[:5],
    }


def main():
    if not DEFAULT_DATASET_PATH.exists():
        raise FileNotFoundError(f"Dataset not found: {DEFAULT_DATASET_PATH}")

    df = pd.read_csv(DEFAULT_DATASET_PATH)
    report = run_feature_audit(df)

    print("=" * 64)
    print("STAGE 3 FEATURE AUDIT REPORT")
    print("=" * 64)
    for key, value in report.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
