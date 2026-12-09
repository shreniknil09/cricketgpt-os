import unittest

from app.api.ml_prediction_v2_routes import (
    predict_match_from_lineup,
    read_v2_model_info,
)
from app.ml.predict_v2 import clear_v2_cache, predict_lineup
from app.schemas.ml_prediction_v2_schema import LineupPredictionRequest


class TestStage6API(unittest.TestCase):
    def setUp(self):
        clear_v2_cache()

    def test_model_info_endpoint(self):
        info = read_v2_model_info()
        self.assertEqual(info["model_version"], "v2.0.0")
        self.assertEqual(info["prediction_point"], "confirmed_xi")

    def test_lineup_prediction_endpoint_and_team_symmetry(self):
        csk_xi = ["MS Dhoni", "RA Jadeja", "RD Gaikwad"]
        mi_xi = ["RG Sharma", "JJ Bumrah", "SA Yadav"]

        forward = predict_match_from_lineup(
            LineupPredictionRequest(
                team1="Mumbai Indians",
                team2="Chennai Super Kings",
                team1_players=mi_xi,
                team2_players=csk_xi,
            )
        )
        reverse = predict_lineup(
            team1="Chennai Super Kings",
            team2="Mumbai Indians",
            team1_players=csk_xi,
            team2_players=mi_xi,
        )

        # Swapping team1 and team2 must give identical team-specific probabilities
        self.assertAlmostEqual(
            forward["team1_win_probability"],
            reverse["team2_win_probability"],
            places=2,
        )
        self.assertAlmostEqual(
            forward["team1_win_probability"] + forward["team2_win_probability"],
            100.0,
            places=2,
        )
        self.assertEqual(forward["model_version"], "v2.0.0")


if __name__ == "__main__":
    unittest.main()
