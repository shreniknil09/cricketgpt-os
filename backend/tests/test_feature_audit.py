import unittest
import pandas as pd

from app.ml.audit_features import DEFAULT_DATASET_PATH, run_feature_audit


class TestFeatureAudit(unittest.TestCase):
    def test_detects_math_and_order_bugs(self):
        df = pd.DataFrame({
            "match_id": ["m1", "m2"],
            "match_date": ["2024-04-01", "2024-04-02"],
            "team_a": ["Team B", "Team A"],  # m1 violates team_a < team_b
            "team_b": ["Team A", "Team B"],
            "team_a_win": [1, 0],
            "team_a_mean_runs": [30.0, 20.0],
            "team_b_mean_runs": [20.0, 25.0],
            "diff_mean_runs": [999.0, -5.0],  # m1 has wrong diff
        })
        report = run_feature_audit(df)
        self.assertEqual(report["team_order_violations"], 1)
        self.assertEqual(report["math_mismatches"], ["diff_mean_runs"])

    def test_v1_dataset_integrity(self):
        df = pd.read_csv(DEFAULT_DATASET_PATH)
        report = run_feature_audit(df)
        self.assertEqual(report["diff_feature_count"], 78)
        self.assertEqual(report["missing_cells"], 0)
        self.assertEqual(report["non_finite_cells"], 0)
        self.assertEqual(report["team_order_violations"], 0)
        self.assertEqual(report["math_mismatches"], [])
        self.assertEqual(report["high_target_corr"], {})


if __name__ == "__main__":
    unittest.main()
