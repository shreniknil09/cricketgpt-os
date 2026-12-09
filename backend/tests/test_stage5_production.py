import unittest
import pandas as pd

from app.ml.predict_v2 import clear_v2_cache, load_v2_artifacts, predict_from_features
from app.ml.train_v2_production import DATA_PATH, METADATA_PATH, MODEL_PATH


class TestStage5Production(unittest.TestCase):
    def setUp(self):
        clear_v2_cache()

    def test_v2_artifacts_exist_and_load(self):
        self.assertTrue(MODEL_PATH.exists())
        self.assertTrue(METADATA_PATH.exists())
        _, metadata = load_v2_artifacts()
        self.assertEqual(metadata["model_version"], "v2.0.0")
        self.assertEqual(metadata["prediction_point"], "confirmed_xi")
        self.assertEqual(metadata["feature_count"], 39)

    def test_predict_from_features_valid_and_schema_checks(self):
        df = pd.read_csv(DATA_PATH)
        _, metadata = load_v2_artifacts()
        sample = df.iloc[0][metadata["feature_columns"]].to_dict()

        result = predict_from_features(sample)
        self.assertIn(result["predicted_winner"], {"team_a", "team_b"})
        self.assertAlmostEqual(
            result["team_a_win_probability"] + result["team_b_win_probability"],
            100.0,
            places=2,
        )
        self.assertEqual(result["model_version"], "v2.0.0")

        # Missing feature must raise ValueError
        incomplete = dict(sample)
        incomplete.pop(metadata["feature_columns"][0])
        with self.assertRaises(ValueError):
            predict_from_features(incomplete)

        # NaN feature must raise ValueError
        bad = dict(sample)
        bad[metadata["feature_columns"][0]] = float("nan")
        with self.assertRaises(ValueError):
            predict_from_features(bad)


if __name__ == "__main__":
    unittest.main()
