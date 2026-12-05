"""Tests for the SQLite database build and the compact app dataset."""

from __future__ import annotations

import sqlite3

import pandas as pd
import pytest

from src.build_database import build_players, build_teams, prepare_deliveries
from src.clean_data import clean_matches
from src.cleaning_rules import CANONICAL_TEAMS, CANONICAL_VENUES
from src.config import APP_DATA_PATH, DB_PATH
from src.match_info import _result_fields, _season_year


def test_season_year_and_result_parsing() -> None:
    assert _season_year("2007/08") == 2008
    assert _season_year("2017") == 2017

    win = _result_fields({"winner": ["Team A"], "winner_runs": ["5"]})
    assert win == {
        "winner": "Team A",
        "result": "won by 5 runs",
        "result_type": "normal",
        "result_margin": 5,
        "margin_type": "runs",
    }

    super_over = _result_fields({"outcome": ["tie"], "eliminator": ["Team B"]})
    assert super_over == {
        "winner": "Team B",
        "result": "won in super over",
        "result_type": "tie_so",
        "result_margin": None,
        "margin_type": "super_over",
    }

    no_result = _result_fields({"outcome": ["no result"]})
    assert no_result["winner"] == "none"
    assert no_result["result_type"] == "no_result"


def test_prepare_deliveries_adds_analysis_flags(sample_raw_df: pd.DataFrame) -> None:
    cleaned = clean_matches(sample_raw_df)
    deliveries = prepare_deliveries(cleaned)

    assert list(deliveries["delivery_id"]) == [1, 2, 3]

    wide = deliveries.loc[deliveries["ball"] == "0.1"].iloc[0]
    assert wide["is_legal_ball"] == 0
    assert wide["bowler_runs"] == 2
    assert wide["is_dot_ball"] == 0

    no_ball = deliveries.loc[deliveries["ball"] == "0.10"].iloc[0]
    assert no_ball["is_legal_ball"] == 0
    assert no_ball["bowler_runs"] == 2

    super_over = deliveries.loc[deliveries["match_id"] == 2].iloc[0]
    assert super_over["is_legal_ball"] == 1
    assert super_over["is_boundary"] == 0  # non_boundary=True is an overthrow
    assert super_over["bowler_runs"] == 6


def test_build_teams_counts_matches_and_wins() -> None:
    matches = pd.DataFrame(
        [
            {"match_id": 1, "season_year": 2020, "team1": "A", "team2": "B", "winner": "A"},
            {"match_id": 2, "season_year": 2021, "team1": "B", "team2": "C", "winner": "B"},
        ]
    )

    teams = build_teams(matches).set_index("team_name")

    assert teams.loc["A", "matches_played"] == 1
    assert teams.loc["A", "wins"] == 1
    assert teams.loc["B", "matches_played"] == 2
    assert teams.loc["B", "wins"] == 1
    assert teams.loc["C", "wins"] == 0
    assert teams.loc["B", "first_season"] == 2020


def test_build_players_batting_and_bowling_stats(sample_raw_df: pd.DataFrame) -> None:
    deliveries = prepare_deliveries(clean_matches(sample_raw_df))
    players = build_players(deliveries).set_index("player_name")

    assert players.loc["G Batter", "runs_scored"] == 6
    assert players.loc["G Batter", "balls_faced"] == 1
    assert players.loc["I Bowler", "wickets_taken"] == 1
    assert players.loc["I Bowler", "balls_bowled"] == 1
    assert players.loc["I Bowler", "runs_conceded"] == 6
    # Retired hurt is not credited to the bowler.
    assert players.loc["F Bowler", "wickets_taken"] == 0


@pytest.mark.skipif(not DB_PATH.exists(), reason="Analytics database has not been built")
def test_database_row_counts_and_foreign_keys() -> None:
    connection = sqlite3.connect(DB_PATH)
    try:
        matches = connection.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
        deliveries = connection.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0]
        orphans = connection.execute(
            """
            SELECT COUNT(*)
            FROM deliveries d
            LEFT JOIN matches m ON m.match_id = d.match_id
            WHERE m.match_id IS NULL
            """
        ).fetchone()[0]
        fk_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        connection.close()

    assert matches == 1_243
    assert deliveries == 295_732
    assert orphans == 0
    assert fk_errors == []


@pytest.mark.skipif(not DB_PATH.exists(), reason="Analytics database has not been built")
def test_match_ids_are_unique() -> None:
    connection = sqlite3.connect(DB_PATH)
    try:
        total, distinct = connection.execute(
            "SELECT COUNT(*), COUNT(DISTINCT match_id) FROM matches"
        ).fetchone()
    finally:
        connection.close()

    assert total == distinct


@pytest.mark.skipif(not DB_PATH.exists(), reason="Analytics database has not been built")
def test_match_outcome_types() -> None:
    connection = sqlite3.connect(DB_PATH)
    try:
        counts = dict(
            connection.execute(
                "SELECT result_type, COUNT(*) FROM matches GROUP BY result_type"
            ).fetchall()
        )
        tie_so_without_winner = connection.execute(
            "SELECT COUNT(*) FROM matches WHERE result_type = 'tie_so' AND winner = 'none'"
        ).fetchone()[0]
    finally:
        connection.close()

    assert counts == {"normal": 1_218, "tie_so": 16, "no_result": 9}
    assert tie_so_without_winner == 0


@pytest.mark.skipif(not DB_PATH.exists(), reason="Analytics database has not been built")
def test_database_names_are_canonical() -> None:
    connection = sqlite3.connect(DB_PATH)
    try:
        team_names = {
            row[0] for row in connection.execute("SELECT team_name FROM teams")
        }
        venues = {row[0] for row in connection.execute("SELECT venue FROM matches")}
        winners = {row[0] for row in connection.execute("SELECT DISTINCT winner FROM matches")}
    finally:
        connection.close()

    assert team_names <= CANONICAL_TEAMS
    assert venues <= CANONICAL_VENUES
    assert winners <= CANONICAL_TEAMS | {"none"}


@pytest.mark.skipif(
    not (DB_PATH.exists() and APP_DATA_PATH.exists()),
    reason="App dataset has not been built",
)
def test_app_database_is_compact_and_complete() -> None:
    app_size_mb = APP_DATA_PATH.stat().st_size / (1024 * 1024)
    assert app_size_mb < 50

    full = sqlite3.connect(DB_PATH)
    app = sqlite3.connect(APP_DATA_PATH)
    try:
        full_matches = full.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
        full_deliveries = full.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0]
        app_matches = app.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
        app_deliveries = app.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0]
        null_teams = app.execute(
            "SELECT COUNT(*) FROM matches WHERE team1_id IS NULL OR team2_id IS NULL"
        ).fetchone()[0]
    finally:
        full.close()
        app.close()

    assert app_matches == full_matches
    assert app_deliveries == full_deliveries
    assert null_teams == 0
