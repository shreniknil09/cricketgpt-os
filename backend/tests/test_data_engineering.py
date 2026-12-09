import unittest
from collections import defaultdict

from app.ml.rich_match_parser import extract_players, parse_innings
from app.ml.player_phase_features import (
    PlayerState,
    TeamState,
    build_player_phase_features,
    calculate_player_match_stats,
    process_match,
)


def _make_match(
    match_id,
    match_date,
    team1,
    team2,
    winner,
    innings=None,
    players=None,
):
    return {
        "match_id": match_id,
        "match_date": match_date,
        "team1": team1,
        "team2": team2,
        "teams": [team1, team2],
        "winner": winner,
        "players": players or {team1: ["P1"], team2: ["P2"]},
        "innings": innings or [],
    }


class TestDataEngineering(unittest.TestCase):
    def test_team_name_normalization(self):
        info = {
            "teams": ["Kolkata Knight Riders", "Rajasthan Royals"],
            "players": {
                "KolkataKnightRiders": ["Player KKR"],
                "RajasthanRoyals": ["Player RR"],
            },
        }
        result = extract_players(info)
        self.assertEqual(
            set(result.keys()),
            {"Kolkata Knight Riders", "Rajasthan Royals"},
        )
        self.assertEqual(result["Kolkata Knight Riders"], ["Player KKR"])
        self.assertEqual(result["Rajasthan Royals"], ["Player RR"])

    def test_no_result_match_handling(self):
        player_states = defaultdict(PlayerState)
        team_states = defaultdict(TeamState)

        no_result_match = _make_match(
            "nr_1", "2024-04-01", "Team A", "Team B", winner=None
        )
        record = process_match(no_result_match, player_states, team_states)

        self.assertIsNone(record)
        self.assertEqual(team_states["Team A"].matches, 1)
        self.assertEqual(team_states["Team A"].decisive_matches, 0)
        self.assertEqual(team_states["Team A"].wins, 0)
        self.assertEqual(len(team_states["Team A"].recent_results), 0)

    def test_same_date_leakage_prevention(self):
        m1 = _make_match("m1", "2024-04-01", "Team A", "Team B", winner="Team A")
        m2 = _make_match("m2", "2024-04-01", "Team A", "Team C", winner="Team C")
        m3 = _make_match("m3", "2024-04-02", "Team A", "Team B", winner="Team A")

        records = build_player_phase_features([m1, m2, m3])
        self.assertEqual(len(records), 3)

        same_day = [r for r in records if r["match_date"] == "2024-04-01"]
        self.assertEqual(len(same_day), 2)
        for rec in same_day:
            self.assertEqual(rec["team1_matches"], 0)
            self.assertEqual(rec["team1_win_rate"], 0.5)

        next_day = [r for r in records if r["match_date"] == "2024-04-02"][0]
        self.assertEqual(next_day["team1_matches"], 2)
        self.assertEqual(next_day["team1_win_rate"], 0.5)

    def test_super_over_flag_and_exclusion(self):
        parsed_so = parse_innings(
            {"team": "Team A", "super_over": True, "overs": []},
            innings_number=3,
        )
        self.assertTrue(parsed_so["super_over"])

        player_states = defaultdict(PlayerState)
        team_states = defaultdict(TeamState)

        innings = [
            {
                "innings_number": 1,
                "team": "Team A",
                "super_over": False,
                "overs": [
                    {
                        "over": 0,
                        "deliveries": [
                            {
                                "batter": "P1",
                                "bowler": "P2",
                                "batter_runs": 4,
                                "extras_runs": 0,
                                "total_runs": 4,
                                "extras": {},
                                "wickets": [],
                            }
                        ],
                    }
                ],
            },
            {
                "innings_number": 3,
                "team": "Team A",
                "super_over": True,
                "overs": [
                    {
                        "over": 0,
                        "deliveries": [
                            {
                                "batter": "P1",
                                "bowler": "P2",
                                "batter_runs": 6,
                                "extras_runs": 0,
                                "total_runs": 6,
                                "extras": {},
                                "wickets": [{"player_out": "P1", "kind": "bowled"}],
                            }
                        ],
                    }
                ],
            },
        ]
        match = _make_match(
            "so_1", "2024-04-01", "Team A", "Team B", winner="Team A", innings=innings
        )
        process_match(match, player_states, team_states)

        self.assertEqual(list(player_states["P1"].runs), [4])
        self.assertEqual(list(player_states["P1"].dismissals), [0])
        self.assertEqual(list(player_states["P2"].wickets), [0])

    def test_delivery_level_cricket_rules(self):
        innings = {
            "overs": [
                {
                    "over": 0,
                    "deliveries": [
                        # Wide: 0 batter balls, 0 bowler legal balls, 1 bowler run
                        {
                            "batter": "B1",
                            "bowler": "BW1",
                            "batter_runs": 0,
                            "extras_runs": 1,
                            "total_runs": 1,
                            "extras": {"wides": 1},
                            "wickets": [],
                        },
                        # No-ball + 4: 1 batter ball, 4 batter runs, 0 bowler legal balls, 5 bowler runs
                        {
                            "batter": "B1",
                            "bowler": "BW1",
                            "batter_runs": 4,
                            "extras_runs": 1,
                            "total_runs": 5,
                            "extras": {"noballs": 1},
                            "wickets": [],
                        },
                        # Leg-bye + run out: 1 batter ball, 1 bowler legal ball, 0 bowler runs, 0 bowler wickets
                        {
                            "batter": "B1",
                            "bowler": "BW1",
                            "batter_runs": 0,
                            "extras_runs": 1,
                            "total_runs": 1,
                            "extras": {"legbyes": 1},
                            "wickets": [{"player_out": "B1", "kind": "run out"}],
                        },
                    ],
                }
            ]
        }

        stats = calculate_player_match_stats(innings)
        self.assertEqual(stats["batting"]["B1"]["runs"], 4)
        self.assertEqual(stats["batting"]["B1"]["balls"], 2)
        self.assertEqual(stats["batting"]["B1"]["boundaries"], 1)
        self.assertEqual(stats["batting"]["B1"]["dismissed"], 1)

        self.assertEqual(stats["bowling"]["BW1"]["runs"], 6)
        self.assertEqual(stats["bowling"]["BW1"]["balls"], 1)
        self.assertEqual(stats["bowling"]["BW1"]["wickets"], 0)


if __name__ == "__main__":
    unittest.main()
