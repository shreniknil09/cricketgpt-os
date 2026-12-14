import unittest

from app.api.assistant_v2_routes import AssistantQuestionRequest, ask_assistant
from app.main import app


class TestStage9Assistant(unittest.TestCase):
    def test_assistant_route_registered(self):
        paths = set(app.openapi()["paths"].keys())
        self.assertIn("/assistant-v2/ask", paths)

    def test_team_head_to_head_grounded(self):
        res = ask_assistant(AssistantQuestionRequest(question="What is the CSK vs MI record?"))
        self.assertEqual(res["intent"], "team_head_to_head")
        self.assertGreater(res["verified_facts"]["matches_played"], 0)
        self.assertIsNone(res["model_prediction"])

    def test_player_comparison_and_model_info(self):
        cmp_res = ask_assistant(AssistantQuestionRequest(question="Compare MS Dhoni and RG Sharma"))
        self.assertEqual(cmp_res["intent"], "player_comparison")
        self.assertEqual(cmp_res["verified_facts"]["player1"], "MS Dhoni")

        model_res = ask_assistant(AssistantQuestionRequest(question="What is the model accuracy?"))
        self.assertEqual(model_res["intent"], "model_info")
        self.assertEqual(model_res["verified_facts"]["model_version"], "v2.0.0")

    def test_unsupported_query_does_not_hallucinate(self):
        res = ask_assistant(AssistantQuestionRequest(question="Who will win the 2099 World Cup?"))
        self.assertEqual(res["intent"], "unsupported")
        self.assertEqual(res["verified_facts"], {})


if __name__ == "__main__":
    unittest.main()
