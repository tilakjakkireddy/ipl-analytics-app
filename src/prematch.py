"""Pre-match win estimate: transparent Elo-style team rating + home effect.

Ratings are updated strictly chronologically (no future leakage). After every
match, the two teams' ratings move toward/away from each other based on the
result. A small home-venue effect is added when a team plays in one of its
home cities.

The pre-match probability for team1 beating team2 is:

    P(team1 wins) = 1 / (1 + 10 ** ((Rb + home_bonus_b) - (Ra + home_bonus_a)) / 400)

Reported honestly against a coin flip and a "always pick the higher-rated team"
baseline on the held-out test seasons.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from src.config import APP_DATA_PATH, DB_PATH, IPL_HOME_CITIES

# Elo parameters.
START_RATING = 1500.0
K_FACTOR = 24.0
HOME_BONUS = 40.0  # rating points added to the home team

# Test seasons (must match src/model_data.py).
TEST_MIN_SEASON = 2025


def _load_matches() -> pd.DataFrame:
    """Load all decided matches sorted chronologically."""
    connection = sqlite3.connect(DB_PATH)
    try:
        frame = pd.read_sql_query(
            """
            SELECT match_id, season_year, date, venue, city, team1, team2, winner, result_type
            FROM matches
            WHERE result_type <> 'no_result'
            ORDER BY date ASC, match_id ASC
            """,
            connection,
        )
    finally:
        connection.close()
    frame["date"] = pd.to_datetime(frame["date"])
    return frame


def _is_home(team: str, city: str | None) -> bool:
    """Return True when ``city`` is one of ``team``'s home cities."""
    if not city:
        return False
    return str(city) in IPL_HOME_CITIES.get(team, ())


def build_elo_ratings() -> pd.DataFrame:
    """Return per-match pre-match Elo probabilities and outcomes.

    Columns: match_id, season_year, date, team1, team2, winner,
    team1_rating_pre, team2_rating_pre, team1_home, team2_home,
    team1_win_prob, team1_won
    """
    matches = _load_matches()

    ratings: dict[str, float] = {}
    rows: list[dict[str, object]] = []

    for _, m in matches.iterrows():
        team1 = str(m["team1"])
        team2 = str(m["team2"])
        city = str(m["city"]) if pd.notna(m["city"]) else ""

        # Pre-match ratings (no future leakage: only past results so far).
        r1 = ratings.get(team1, START_RATING)
        r2 = ratings.get(team2, START_RATING)

        home1 = _is_home(team1, city)
        home2 = _is_home(team2, city)

        adj1 = r1 + (HOME_BONUS if home1 else 0.0)
        adj2 = r2 + (HOME_BONUS if home2 else 0.0)

        # Elo expected score for team1.
        win_prob = 1.0 / (1.0 + 10.0 ** ((adj2 - adj1) / 400.0))

        team1_won = int(str(m["winner"]) == team1)

        rows.append(
            {
                "match_id": int(m["match_id"]),
                "season_year": int(m["season_year"]),
                "date": m["date"],
                "team1": team1,
                "team2": team2,
                "winner": str(m["winner"]),
                "team1_rating_pre": r1,
                "team2_rating_pre": r2,
                "team1_home": bool(home1),
                "team2_home": bool(home2),
                "team1_win_prob": win_prob,
                "team1_won": team1_won,
            }
        )

        # ---- Update ratings after the match (no future leakage) ----
        expected1 = win_prob
        expected2 = 1.0 - expected1
        actual1 = float(team1_won)
        actual2 = 1.0 - actual1

        ratings[team1] = r1 + K_FACTOR * (actual1 - expected1)
        ratings[team2] = r2 + K_FACTOR * (actual2 - expected2)

    return pd.DataFrame(rows)


def evaluate_test() -> dict[str, object]:
    """Evaluate Elo on test seasons versus coin flip and higher-rated baseline."""
    frame = build_elo_ratings()
    test = frame[frame["season_year"] >= TEST_MIN_SEASON].copy()

    y = test["team1_won"]
    proba = test["team1_win_prob"]

    # Coin flip baseline: accuracy = 50% by definition.
    coin_flip_accuracy = 0.5

    # Always pick the higher-rated team (threshold 0.5 on Elo prob = higher adjusted rating).
    higher_rated_preds = (proba >= 0.5).astype(int)
    higher_rated_accuracy = float((higher_rated_preds == y).mean())

    # Elo model itself (same binary prediction at threshold 0.5, plus calibrated probabilities).
    elo_preds = higher_rated_preds  # same rule at 0.5 threshold
    elo_accuracy = float((elo_preds == y).mean())
    elo_log_loss = float(__import__("sklearn.metrics", fromlist=["log_loss"]).log_loss(y, proba))
    elo_brier = float(__import__("sklearn.metrics", fromlist=["brier_score_loss"]).brier_score_loss(y, proba))
    try:
        elo_auc = float(__import__("sklearn.metrics", fromlist=["roc_auc_score"]).roc_auc_score(y, proba))
    except ValueError:
        elo_auc = float("nan")

    beats_coin = elo_accuracy > coin_flip_accuracy
    beats_baseline = elo_accuracy > higher_rated_accuracy
    # At threshold 0.5, Elo binary prediction == higher-rated baseline by construction.
    # The meaningful comparison is calibration (Brier / log loss) and whether
    # the rating adds information beyond static strength.

    result = {
        "test_matches": int(len(test)),
        "test_seasons": sorted(test["season_year"].unique().tolist()),
        "coin_flip_accuracy": coin_flip_accuracy,
        "higher_rated_baseline_accuracy": higher_rated_accuracy,
        "elo_accuracy": elo_accuracy,
        "elo_log_loss": elo_log_loss,
        "elo_brier": elo_brier,
        "elo_roc_auc": elo_auc,
        "beats_coin_flip": beats_coin,
        "beats_higher_rated_baseline": beats_baseline,
        "low_confidence": not beats_baseline,
    }
    return result


if __name__ == "__main__":
    result = evaluate_test()
    for key, value in result.items():
        print(f"{key}: {value}")
