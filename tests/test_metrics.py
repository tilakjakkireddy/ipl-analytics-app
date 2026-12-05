"""Tests for the reusable metrics library."""

from __future__ import annotations

import sqlite3

import numpy as np
import pandas as pd
import pytest

from src import metrics
from src.config import APP_DATA_PATH

pytestmark = pytest.mark.skipif(
    not APP_DATA_PATH.exists(),
    reason="App database has not been built",
)


def _scalar(sql: str, params: tuple[object, ...] = ()) -> object:
    """Run a one-value SQL query against the app database."""
    connection = sqlite3.connect(APP_DATA_PATH)
    try:
        return connection.execute(sql, params).fetchone()[0]
    finally:
        connection.close()


def test_total_matches_and_decided_matches() -> None:
    assert _scalar("SELECT COUNT(*) FROM matches") == 1_243
    assert _scalar("SELECT COUNT(*) FROM matches WHERE result_type <> 'no_result'") == 1_234
    assert _scalar("SELECT COUNT(*) FROM matches WHERE result_type = 'no_result'") == 9
    assert _scalar("SELECT COUNT(*) FROM matches WHERE result_type = 'tie_so'") == 16


def test_known_player_runs_match_sql() -> None:
    sql_runs = _scalar(
        """
        SELECT SUM(d.runs_off_bat)
        FROM deliveries d
        JOIN players p ON p.player_id = d.batter_id
        WHERE p.player_name = 'V Kohli'
        """
    )
    frame = metrics.batter_summary({"batter": "V Kohli"})

    assert len(frame) == 1
    assert int(frame.iloc[0]["runs"]) == sql_runs == 9_346
    assert int(frame.iloc[0]["balls_faced"]) == 6_930


def test_known_bowler_wickets_match_sql() -> None:
    sql_wickets = _scalar(
        """
        SELECT COUNT(*)
        FROM deliveries d
        JOIN players p ON p.player_id = d.bowler_id
        JOIN wicket_types wt ON wt.wicket_type_id = d.wicket_type_id
        WHERE p.player_name = 'YS Chahal'
          AND d.is_wicket = 1
          AND wt.wicket_type NOT IN ('run out', 'retired hurt', 'obstructing the field', 'retired out')
        """
    )
    frame = metrics.bowler_summary({"bowler": "YS Chahal"})

    assert len(frame) == 1
    assert int(frame.iloc[0]["wickets"]) == sql_wickets == 233


def test_strike_rate_and_safe_division_on_hand_made_values() -> None:
    assert metrics.strike_rate(50, 40) == 125.0
    assert metrics.batting_average(50, 2) == 25.0
    assert metrics.economy(30, 30) == 6.0
    assert metrics.bowling_average(30, 3) == 10.0
    assert metrics.bowling_strike_rate(30, 3) == 10.0
    assert metrics.percentage(25, 50) == 50.0

    # No division by zero: rate metrics return None instead of inf/NaN.
    assert metrics.strike_rate(10, 0) is None
    assert metrics.batting_average(10, 0) is None
    assert metrics.economy(10, 0) is None
    assert metrics.bowling_average(10, 0) is None
    assert metrics.bowling_strike_rate(0, 0) is None
    assert metrics.percentage(1, 0) is None
    assert metrics.safe_divide(None, 10) is None


def test_phase_totals_add_up_to_batting_total() -> None:
    total = metrics.batter_summary({"batter": "V Kohli"}).iloc[0]
    phases = metrics.phase_stats("V Kohli", role="batter")

    sql_dot_balls = _scalar(
        """
        SELECT SUM(CASE WHEN d.is_wide = 0 AND d.runs_off_bat = 0 THEN 1 ELSE 0 END)
        FROM deliveries d
        JOIN players p ON p.player_id = d.batter_id
        WHERE p.player_name = 'V Kohli'
        """
    )

    assert len(phases) == 3
    assert int(phases["runs"].sum()) == int(total["runs"])
    assert int(phases["balls_faced"].sum()) == int(total["balls_faced"])
    assert int(phases["dot_balls"].sum()) == int(sql_dot_balls)


def test_phase_totals_add_up_to_bowling_total() -> None:
    total = metrics.bowler_summary({"bowler": "YS Chahal"}).iloc[0]
    phases = metrics.phase_stats("YS Chahal", role="bowler")

    assert len(phases) == 3
    assert int(phases["legal_balls"].sum()) == int(total["legal_balls"])
    assert int(phases["runs_conceded"].sum()) == int(total["runs_conceded"])
    assert int(phases["wickets"].sum()) == int(total["wickets"])


def test_team_win_percentages_exclude_no_results() -> None:
    frame = metrics.team_summary()

    assert int(frame["scheduled_matches"].sum()) == 2 * 1_243
    assert int(frame["decided_matches"].sum()) == 2 * 1_234
    assert int(frame["no_results"].sum()) == 2 * 9
    assert frame["win_pct"].between(0, 100).all()
    assert not np.isinf(frame["win_pct"]).any()


def test_toss_impact_and_venue_summary() -> None:
    toss = metrics.toss_impact()
    assert set(toss["toss_decision"]) == {"bat", "field"}
    assert toss["decided_matches"].sum() == 1_234

    venues = metrics.venue_summary(min_matches=10)
    assert not venues.empty
    assert (venues["matches"] >= 10).all()
    assert venues["chase_win_pct"].between(0, 100).all()


def test_top_n_thresholds_and_sorting() -> None:
    batters = metrics.top_n("runs", n=5, min_balls=1_000)
    assert len(batters) == 5
    assert batters.iloc[0]["batter"] == "V Kohli"
    assert batters["runs"].is_monotonic_decreasing
    assert (batters["balls_faced"] >= 1_000).all()

    bowlers = metrics.top_n("economy", n=5, role="bowler", min_balls=600)
    assert len(bowlers) == 5
    assert bowlers["economy"].is_monotonic_increasing
    assert (bowlers["legal_balls"] >= 600).all()

    with pytest.raises(ValueError):
        metrics.top_n("not_a_metric")
    with pytest.raises(ValueError):
        metrics.top_n("runs", role="coach")
    with pytest.raises(ValueError):
        metrics.top_n("runs", n=0)


def test_player_compare_and_matchup() -> None:
    compare = metrics.player_compare("V Kohli", "RG Sharma")
    assert set(compare["player"]) == {"V Kohli", "RG Sharma"}
    assert "batter" in set(compare["role"])

    matchup = metrics.batter_vs_bowler("V Kohli", "YS Chahal")
    assert len(matchup) == 1
    assert int(matchup.iloc[0]["balls"]) > 0
    assert int(matchup.iloc[0]["runs"]) >= 0
    assert matchup.iloc[0]["strike_rate"] is not None

    with pytest.raises(ValueError):
        metrics.batter_vs_bowler("Nobody", "YS Chahal")


def test_hyderabad_and_season_trends() -> None:
    hyderabad = metrics.hyderabad_summary()
    assert len(hyderabad) == 1
    assert int(hyderabad.iloc[0]["matches"]) == 90
    assert int(hyderabad.iloc[0]["srh_matches"]) > 0
    assert 0 <= float(hyderabad.iloc[0]["srh_win_pct"]) <= 100

    trend = metrics.season_trend()
    assert len(trend) == 18
    assert trend["run_rate"].notna().all()
    assert not np.isinf(trend["run_rate"]).any()


def test_unknown_filters_and_players_raise() -> None:
    with pytest.raises(ValueError):
        metrics.batter_summary({"coach": "Someone"})
    with pytest.raises(ValueError):
        metrics.bowler_summary({"coach": "Someone"})
    with pytest.raises(ValueError):
        metrics.batter_summary({"batter": "Nobody"})
    with pytest.raises(ValueError):
        metrics.phase_stats("Nobody", role="batter")
    with pytest.raises(ValueError):
        metrics.phase_stats("V Kohli", role="coach")
