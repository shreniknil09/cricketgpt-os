import unittest
import numpy as np
import pandas as pd

from app.ml.tune_and_calibrate_v2 import (
    fit_predict_calibrated_logreg,
    get_mean_diff_features,
)


class TestStage4Tuning(unittest.TestCase):
    def test_selects_only_mean_diff_features(self):
        df = pd.DataFrame({
            "match_id": ["m1"],
            "team_a_win": [1],
            "diff_mean_runs": [5.0],
            "diff_sum_runs": [55.0],
            "diff_mean_balls": [3.0],
        })
        cols = get_mean_diff_features(df)
        self.assertEqual(cols, ["diff_mean_runs", "diff_mean_balls"])

    def test_calibrated_logreg_outputs_valid_probabilities(self):
        rng = np.random.default_rng(42)
        X_train = pd.DataFrame({
            "diff_mean_a": rng.normal(size=100),
            "diff_mean_b": rng.normal(size=100),
        })
        y_train = pd.Series((X_train["diff_mean_a"] > 0).astype(int))
        X_test = pd.DataFrame({
            "diff_mean_a": [1.5, -1.5],
            "diff_mean_b": [0.2, -0.2],
        })

        preds, probs = fit_predict_calibrated_logreg(X_train, y_train, X_test)
        self.assertEqual(len(preds), 2)
        self.assertEqual(len(probs), 2)
        self.assertTrue(np.all((probs >= 0.0) & (probs <= 1.0)))
        self.assertTrue(set(preds).issubset({0, 1}))


if __name__ == "__main__":
    unittest.main()
