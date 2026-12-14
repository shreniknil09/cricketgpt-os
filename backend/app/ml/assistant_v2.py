import re

from app.ml.intelligence_v2 import (
    compare_players,
    compare_teams,
    list_known_players,
    list_known_teams,
)
from app.ml.predict_v2 import load_latest_player_snapshots, load_v2_artifacts


TEAM_ALIASES = {
    "csk": "Chennai Super Kings",
    "mi": "Mumbai Indians",
    "kkr": "Kolkata Knight Riders",
    "rr": "Rajasthan Royals",
    "srh": "Sunrisers Hyderabad",
    "dc": "Delhi Capitals",
    "pbks": "Punjab Kings",
    "gt": "Gujarat Titans",
    "lsg": "Lucknow Super Giants",
    "rcb": "Royal Challengers",
}

GROUNDING_NOTE = (
    "Verified facts come directly from Cricsheet v1 snapshots and match history. "
    "Model metrics and win probabilities are probabilistic estimates, not guarantees."
)


def _find_teams_in_text(text: str) -> list[str]:
    lowered = text.lower()
    known = list_known_teams()
    matched = []

    for team in known:
        if team.lower() in lowered and team not in matched:
            matched.append(team)

    tokens = set(re.findall(r"[a-z]+", lowered))
    for alias, target in TEAM_ALIASES.items():
        if alias in tokens:
            for team in known:
                if target.lower() in team.lower() and team not in matched:
                    matched.append(team)
                    break

    return matched


def _find_players_in_text(text: str) -> list[str]:
    lowered = text.lower()
    players = sorted(list_known_players(limit=5000), key=len, reverse=True)
    hits = []
    for p in players:
        if len(p) < 4:
            continue
        match = re.search(rf"\b{re.escape(p.lower())}\b", lowered)
        if match:
            hits.append((match.start(), p))
    hits.sort(key=lambda item: item[0])
    return [p for _, p in hits[:2]]


def answer_cricket_question(question: str) -> dict:
    q = (question or "").strip()
    if not q:
        raise ValueError("Question cannot be empty.")

    lowered = q.lower()

    # 1. Model / accuracy questions
    if any(k in lowered for k in ("model", "accuracy", "roc", "auc", "version", "prediction point")):
        _, meta = load_v2_artifacts()
        m = meta["walk_forward_pooled_metrics"]
        return {
            "question": q,
            "intent": "model_info",
            "answer": (
                f"CricketGPT OS uses {meta['algorithm']} ({meta['model_version']}) "
                f"targeting the '{meta['prediction_point']}' prediction point across "
                f"{meta['feature_count']} pre-match features and {meta['training_matches']} matches. "
                f"Walk-forward pooled accuracy is {m['accuracy']:.4f} and ROC-AUC is {m['roc_auc']:.4f}."
            ),
            "verified_facts": meta,
            "model_prediction": None,
            "grounding_note": GROUNDING_NOTE,
        }

    # 2. Team head-to-head questions
    teams = _find_teams_in_text(q)
    if len(teams) >= 2:
        h2h = compare_teams(teams[0], teams[1])
        return {
            "question": q,
            "intent": "team_head_to_head",
            "answer": (
                f"In {h2h['matches_played']} recorded matches between {h2h['team1']} and {h2h['team2']}, "
                f"{h2h['team1']} won {h2h['team1_wins']} ({h2h['team1_win_rate']}%) and "
                f"{h2h['team2']} won {h2h['team2_wins']} ({h2h['team2_win_rate']}%)."
            ),
            "verified_facts": h2h,
            "model_prediction": None,
            "grounding_note": GROUNDING_NOTE,
        }

    # 3. Player comparison or single-player stats
    players = _find_players_in_text(q)
    if len(players) >= 2:
        cmp_data = compare_players(players[0], players[1])
        p1, p2 = cmp_data["player1_stats"], cmp_data["player2_stats"]
        return {
            "question": q,
            "intent": "player_comparison",
            "answer": (
                f"{players[0]} has {int(p1['prior_xi_appearances'])} prior XI appearances "
                f"(recent batting SR {p1['recent_batting_strike_rate']}, bowling economy {p1['recent_bowling_economy']}), "
                f"compared to {players[1]} with {int(p2['prior_xi_appearances'])} appearances "
                f"(recent batting SR {p2['recent_batting_strike_rate']}, bowling economy {p2['recent_bowling_economy']})."
            ),
            "verified_facts": cmp_data,
            "model_prediction": None,
            "grounding_note": GROUNDING_NOTE,
        }

    if len(players) == 1:
        p = players[0]
        stats = load_latest_player_snapshots()[p]
        return {
            "question": q,
            "intent": "player_profile",
            "answer": (
                f"Latest pre-match snapshot for {p}: {int(stats['prior_xi_appearances'])} prior XI appearances, "
                f"{int(stats['recent_batting_runs'])} recent batting runs (SR {stats['recent_batting_strike_rate']}), "
                f"and {int(stats['recent_bowling_wickets'])} recent wickets (economy {stats['recent_bowling_economy']})."
            ),
            "verified_facts": {"player": p, "stats": stats},
            "model_prediction": None,
            "grounding_note": GROUNDING_NOTE,
        }

    # 4. Safe fallback (never invent stats)
    return {
        "question": q,
        "intent": "unsupported",
        "answer": (
            "I could not match a known player, team pair, or model topic in the verified dataset. "
            "Try asking about two teams (e.g., 'CSK vs MI'), two players (e.g., 'MS Dhoni vs RG Sharma'), "
            "a single player's recent stats, or the model's accuracy."
        ),
        "verified_facts": {},
        "model_prediction": None,
        "grounding_note": GROUNDING_NOTE,
    }
