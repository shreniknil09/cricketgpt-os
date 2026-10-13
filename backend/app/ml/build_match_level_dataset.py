from pathlib import Path

import numpy as np
import pandas as pd


INPUT_PATH = Path("app/data/ml/player_match_features_v1.csv")
OUTPUT_PATH = Path("app/data/ml/match_level_features_v1.csv")


def main():
    if not INPUT_PATH.exists():
        raise FileNotFoundError(f"Input dataset not found: {INPUT_PATH}")

    df = pd.read_csv(INPUT_PATH)

    required = {
        "match_id",
        "match_date",
        "team",
        "opponent",
        "player_name",
        "winner",
        "team_won",
    }

    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Required columns missing: {sorted(missing)}")

    if df[list(required)].isna().any().any():
        raise ValueError("Missing values found in required columns.")

    if not set(df["team_won"].unique()).issubset({0, 1}):
        raise ValueError("team_won must contain only 0 and 1.")

    # Predictive features are numeric historical statistics only.
    # Identifiers and post-match labels are explicitly excluded.
    excluded = {"match_id", "team_won"}
    numeric_features = [
        c for c in df.select_dtypes(include="number").columns
        if c not in excluded
    ]

    if not numeric_features:
        raise ValueError("No numeric historical features found.")

    for col in numeric_features:
        df[col] = pd.to_numeric(df[col], errors="raise")

    df["match_date"] = pd.to_datetime(
        df["match_date"], errors="raise"
    ).dt.strftime("%Y-%m-%d")

    output_rows = []
    errors = []

    for match_id, match_df in df.groupby("match_id", sort=False):
        dates = match_df["match_date"].unique()
        if len(dates) != 1:
            errors.append(f"{match_id}: inconsistent match dates")
            continue

        teams = sorted(match_df["team"].unique().tolist())
        if len(teams) != 2:
            errors.append(f"{match_id}: expected 2 teams, got {len(teams)}")
            continue

        team_a, team_b = teams
        team_data = {}

        valid_match = True

        for team in teams:
            team_df = match_df[match_df["team"] == team]

            labels = team_df["team_won"].unique()
            if len(labels) != 1:
                errors.append(f"{match_id}: inconsistent labels for {team}")
                valid_match = False
                break

            opponents = team_df["opponent"].unique()
            if len(opponents) != 1 or opponents[0] != (
                team_b if team == team_a else team_a
            ):
                errors.append(f"{match_id}: inconsistent opponent for {team}")
                valid_match = False
                break

            # Validate the post-match winner against the team-relative label.
            winners = team_df["winner"].unique()
            if len(winners) != 1:
                errors.append(f"{match_id}: inconsistent winner field")
                valid_match = False
                break

            expected_label = int(winners[0] == team)
            if int(labels[0]) != expected_label:
                errors.append(f"{match_id}: winner/label mismatch for {team}")
                valid_match = False
                break

            if winners[0] not in teams:
                errors.append(f"{match_id}: winner is not one of the two teams")
                valid_match = False
                break

            # Ensure each player contributes no more than one row per team.
            if team_df["player_name"].duplicated().any():
                errors.append(f"{match_id}: duplicate player rows for {team}")
                valid_match = False
                break

            team_data[team] = {
                "label": int(labels[0]),
                "features": team_df[numeric_features],
            }

        if not valid_match:
            continue

        if team_data[team_a]["label"] + team_data[team_b]["label"] != 1:
            errors.append(f"{match_id}: expected exactly one winning team")
            continue

        row = {
            "match_id": match_id,
            "match_date": dates[0],
            "team_a": team_a,
            "team_b": team_b,
            "team_a_win": team_data[team_a]["label"],
        }

        # Build team means, sums, and paired differences.
        for aggregation in ("mean", "sum"):
            stats_a = getattr(
                team_data[team_a]["features"], aggregation
            )()
            stats_b = getattr(
                team_data[team_b]["features"], aggregation
            )()

            for feature in numeric_features:
                a_value = float(stats_a[feature])
                b_value = float(stats_b[feature])

                row[f"team_a_{aggregation}_{feature}"] = a_value
                row[f"team_b_{aggregation}_{feature}"] = b_value
                row[f"diff_{aggregation}_{feature}"] = a_value - b_value

        output_rows.append(row)

    if errors:
        preview = "\n".join(errors[:20])
        raise ValueError(
            f"Dataset validation failed with {len(errors)} issue(s):\n"
            f"{preview}\nNo output was written."
        )

    result = pd.DataFrame(output_rows)

    if result.empty:
        raise ValueError("No valid match records were created.")

    if result["match_id"].duplicated().any():
        raise ValueError("Output contains duplicate match IDs.")

    if result["team_a_win"].isna().any():
        raise ValueError("Missing target labels in output.")

    if not set(result["team_a_win"].unique()).issubset({0, 1}):
        raise ValueError("Invalid target labels in output.")

    # All model inputs must be numeric, finite, and label-free.
    metadata = {
        "match_id", "match_date", "team_a", "team_b", "team_a_win"
    }
    model_features = [
        c for c in result.columns
        if c not in metadata
    ]

    if any(
        c in model_features
        for c in ("winner", "team_won", "player_name", "opponent")
    ):
        raise ValueError("Potential label or identifier leakage detected.")

    values = result[model_features].to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("Non-finite feature values detected.")

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    result = result.sort_values(
        ["match_date", "match_id"]
    ).reset_index(drop=True)
    result.to_csv(OUTPUT_PATH, index=False)

    print("=" * 70)
    print("MATCH-LEVEL DATASET BUILD SUCCESSFUL")
    print("=" * 70)
    print(f"Input player rows: {len(df)}")
    print(f"Input unique matches: {df['match_id'].nunique()}")
    print(f"Output matches: {len(result)}")
    print(f"Output columns: {len(result.columns)}")
    print(f"Numeric historical player features: {len(numeric_features)}")
    print(f"Modeling difference features: {len(model_features) // 3}")
    print(f"Duplicate match IDs: {result['match_id'].duplicated().sum()}")
    print(f"Missing cells: {int(result.isna().sum().sum())}")
    print("\nTarget distribution:")
    print(result["team_a_win"].value_counts().sort_index().to_string())
    print("\nDate range:")
    print(f"{result['match_date'].min()} to {result['match_date'].max()}")
    print(f"\nOutput: {OUTPUT_PATH.resolve()}")

    print("\nSample rows:")
    print(
        result[
            ["match_id", "match_date", "team_a", "team_b", "team_a_win"]
        ].head(5).to_string(index=False)
    )

    print("\nPASS: One row per match, labels validated, no non-finite features.")


if __name__ == "__main__":
    main()
