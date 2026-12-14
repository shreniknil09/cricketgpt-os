import unittest

from app.api.assistant_v2_routes import AssistantQuestionRequest, ask_assistant
from app.api.intelligence_v2_routes import (
    get_players,
    get_teams,
    post_explain_lineup,
)
from app.api.ml_prediction_v2_routes import read_v2_model_info
from app.main import FRONTEND_INDEX, app, serve_dashboard
from app.schemas.ml_prediction_v2_schema import LineupPredictionRequest


class TestStage10EndToEnd(unittest.TestCase):
    def test_full_platform_workflow(self):
        # 1. Model metadata is live
        info = read_v2_model_info()
        self.assertEqual(info["model_version"], "v2.0.0")
        self.assertEqual(info["prediction_point"], "confirmed_xi")

        # 2. Teams and players resolve from verified Cricsheet store
        teams = get_teams()["teams"]
        self.assertIn("Chennai Super Kings", teams)
        self.assertIn("Mumbai Indians", teams)
        players = get_players(q="Bumrah", limit=5)["players"]
        self.assertIn("JJ Bumrah", players)

        # 3. Explainable prediction returns probabilities + 5 drivers + H2H
        pred = post_explain_lineup(
            LineupPredictionRequest(
                team1="Chennai Super Kings",
                team2="Mumbai Indians",
                team1_players=["MS Dhoni", "RA Jadeja", "RD Gaikwad"],
                team2_players=["RG Sharma", "JJ Bumrah", "SA Yadav"],
            )
        )
        self.assertEqual(len(pred["top_drivers"]), 5)
        self.assertGreater(pred["head_to_head"]["matches_played"], 0)

        # 4. Grounded assistant answers from verified facts
        ans = ask_assistant(AssistantQuestionRequest(question="What is the CSK vs MI record?"))
        self.assertEqual(ans["intent"], "team_head_to_head")
        self.assertEqual(ans["verified_facts"]["matches_played"], pred["head_to_head"]["matches_played"])

        # 5. Dashboard HTML is present and served
        self.assertTrue(FRONTEND_INDEX.exists())
        resp = serve_dashboard()
        self.assertEqual(str(resp.path), str(FRONTEND_INDEX))
        self.assertIn("/ml-prediction-v2/predict-lineup", app.openapi()["paths"])


if __name__ == "__main__":
    unittest.main()
