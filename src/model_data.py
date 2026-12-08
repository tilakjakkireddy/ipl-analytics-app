"""Build ball-by-ball chase states for win-probability modelling.

Reads from the compact app database (``data/app/ipl_app.db``) and produces a
flat table of chase states: one row per ball of the 2nd innings of a normal,
decided match.

Every row represents the state of the chase *after* that ball was completed,
and the label is whether the chasing team went on to win the match.

Splits are by match and by time (season), never by row: all balls of one match
stay in the same split. Train on older seasons, validate on a middle block,
test on the latest two seasons.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from src.config import APP_DATA_PATH

# A T20 innings has 120 legal balls (20 overs x 6).
MAX_LEGAL_BALLS = 120
# Wickets in a full innings.
MAX_WICKETS = 10

# Temporal split boundaries (inclusive season_year).
TRAIN_MAX_SEASON = 2022
VAL_MIN_SEASON = 2023
VAL_MAX_SEASON = 2024
TEST_MIN_SEASON = 2025


def _load_frames() -> pd.DataFrame:
    """Join deliveries with match facts, keeping normal decided matches only.

    The compact app database stores team/venue/winner as integer IDs, so we
    join the lookup tables to recover names. Only ``data/app/ipl_app.db`` is
    read (tracked by git); ``data/ipl.db`` is build-time only and never read
    at runtime.
    """
    connection = _get_connection()
    try:
        deliveries = pd.read_sql_query(
            """
            SELECT d.match_id, d.innings, d.over_number, d.delivery_in_over,
                   bt.team_name AS batting_team, bw.team_name AS bowling_team,
                   d.total_runs, d.is_wicket, d.is_legal_ball
            FROM deliveries d
            JOIN teams bt ON bt.team_id = d.batting_team_id
            JOIN teams bw ON bw.team_id = d.bowling_team_id
            WHERE d.is_super_over = 0
            """,
            connection,
        )
        matches = pd.read_sql_query(
            """
            SELECT m.match_id, m.season_year, m.date, v.venue,
                   t1.team_name AS team1, t2.team_name AS team2,
                   w.team_name AS winner, m.result_type
            FROM matches m
            JOIN venues v ON v.venue_id = m.venue_id
            JOIN teams t1 ON t1.team_id = m.team1_id
            JOIN teams t2 ON t2.team_id = m.team2_id
            LEFT JOIN teams w ON w.team_id = m.winner_id
            WHERE m.result_type = 'normal'
            """,
            connection,
        )
    finally:
        pass  # cached resource; Streamlit manages the connection lifecycle

    frame = deliveries.merge(matches, on="match_id", how="inner")
    frame = frame.sort_values(
        ["match_id", "innings", "over_number", "delivery_in_over"]
    ).reset_index(drop=True)
    return frame


def build_chase_states() -> pd.DataFrame:
    """Return one row per 2nd-innings ball with chase features and the win label.

    Columns
    -------
    match_id, season_year, date, venue, team1, team2, batting_team, bowling_team,
    winner, target, runs_needed, balls_left, wickets_in_hand,
    required_run_rate, current_run_rate, runs_last_12_balls, chase_win
    """
    frame = _load_frames()

    # Target per match = total runs scored in innings 1.
    targets = (
        frame[frame["innings"] == 1]
        .groupby("match_id")["total_runs"]
        .sum()
        .rename("target")
    )
    frame = frame.merge(targets, on="match_id", how="left")

    # Keep only 2nd-innings rows with a valid target (completed first innings).
    chase = frame[frame["innings"] == 2].copy()
    chase = chase[chase["target"].notna()].reset_index(drop=True)

    # Cumulative stats within each match, computed after each ball.
    chase["cum_runs"] = chase.groupby("match_id")["total_runs"].cumsum()
    chase["cum_wickets"] = chase.groupby("match_id")["is_wicket"].cumsum()
    chase["cum_legal_balls"] = chase.groupby("match_id")["is_legal_ball"].cumsum()

    chase["runs_needed"] = chase["target"] - chase["cum_runs"]
    chase["balls_left"] = MAX_LEGAL_BALLS - chase["cum_legal_balls"]
    chase["wickets_in_hand"] = MAX_WICKETS - chase["cum_wickets"]

    # Run rates, guarded against zero denominators.
    chase["overs_bowled"] = chase["cum_legal_balls"] / 6.0
    chase["overs_left"] = chase["balls_left"] / 6.0
    chase["required_run_rate"] = chase["runs_needed"] / chase["overs_left"].clip(
        lower=0.1
    )
    chase["current_run_rate"] = chase["cum_runs"] / chase["overs_bowled"].clip(
        lower=0.1
    )

    # Runs scored in the last 12 legal balls (momentum feature).
    chase["runs_last_12_balls"] = _runs_last_12(chase)

    # Label: did the chasing team win the match?
    chase["chase_win"] = (chase["batting_team"] == chase["winner"]).astype(int)

    # Label split by match and time, never by row.
    chase["split"] = _assign_split(chase)

    columns = [
        "match_id",
        "season_year",
        "date",
        "venue",
        "team1",
        "team2",
        "batting_team",
        "bowling_team",
        "winner",
        "target",
        "runs_needed",
        "balls_left",
        "wickets_in_hand",
        "required_run_rate",
        "current_run_rate",
        "runs_last_12_balls",
        "chase_win",
        "split",
    ]
    return chase[columns]


def _runs_last_12(chase: pd.DataFrame) -> pd.Series:
    """Runs scored in the last 12 legal balls, per match, forward-filled."""
    result = pd.Series(0.0, index=chase.index, dtype="float64")
    for match_id, group in chase.groupby("match_id"):
        legal_mask = group["is_legal_ball"] == 1
        legal_idx = group.index[legal_mask]
        if len(legal_idx) == 0:
            continue
        legal_runs = chase.loc[legal_idx, "total_runs"]
        rolling = legal_runs.rolling(window=12, min_periods=1).sum()
        values = pd.Series(float("nan"), index=group.index, dtype="float64")
        values.loc[legal_idx] = rolling.values
        # Forward fill so non-legal balls inherit the most recent legal-ball value.
        values = values.ffill().fillna(0.0)
        result.loc[group.index] = values.values
    return result


def _assign_split(chase: pd.DataFrame) -> pd.Series:
    """Assign train/validation/test by match season, all balls of a match together."""
    match_season = chase.groupby("match_id")["season_year"].first()

    def split_for(season: int) -> str:
        if season <= TRAIN_MAX_SEASON:
            return "train"
        if season <= VAL_MAX_SEASON:
            return "val"
        return "test"

    return chase["match_id"].map(match_season.map(split_for))


def split_frames(chase: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Return ``{"train": ..., "val": ..., "test": ...}`` frames by the ``split`` column."""
    return {name: chase[chase["split"] == name].copy() for name in ("train", "val", "test")}


def feature_columns() -> list[str]:
    """Return the model feature column names."""
    return [
        "runs_needed",
        "balls_left",
        "wickets_in_hand",
        "required_run_rate",
        "current_run_rate",
        "target",
        "runs_last_12_balls",
    ]


LABEL_COLUMN = "chase_win"


def _get_connection() -> sqlite3.Connection:
    """Open a read-only SQLite connection to the app database.

    A new connection is opened per call (SQLite connections are thread-bound,
    so they cannot be cached across Streamlit reruns reliably). Read-only URI
    prevents accidental writes; PRAGMAs size the page cache and memory-map.
    """
    uri = f"file:{APP_DATA_PATH}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.execute("PRAGMA cache_size = -65536")   # 64 MB page cache
    conn.execute("PRAGMA mmap_size = 268435456")  # 256 MB memory map
    conn.execute("PRAGMA temp_store = MEMORY")    # temp tables in RAM
    return conn


def warm_cache() -> None:
    """Preload commonly used reference data so the first click is fast.

    Call once at app start (from each page render is fine; st.cache_data makes
    subsequent calls no-ops).
    """
    from app import data  # imported here to avoid circularity at module load

    data.active_team_names()
    data.venue_options(include_all_stadiums=True)
    data.player_directory()


def _runs_last_12_single(total_runs: pd.Series, is_legal_ball: pd.Series) -> pd.Series:
    """Runs scored in the last 12 legal balls for a single match, forward-filled.

    Non-legal balls inherit the most recent legal-ball value, matching the
    behaviour of ``_runs_last_12`` used by ``build_chase_states``.
    """
    legal_mask = is_legal_ball == 1
    legal_runs = total_runs[legal_mask]
    rolling = legal_runs.rolling(window=12, min_periods=1).sum()
    result = pd.Series(float("nan"), index=total_runs.index, dtype="float64")
    result.loc[legal_mask] = rolling.values
    result = result.ffill().fillna(0.0)
    return result


def get_match_chase_states(match_id: int) -> pd.DataFrame:
    """Return per-ball chase states for one match's 2nd innings.

    Uses a targeted SQL query that computes chase features for only this
    match (with window functions), instead of building all chase states
    (140k+ rows) across every match and filtering. Includes the model
    features plus over/ball labels and the actual runs scored on each ball,
    so the UI can draw the win-probability curve and mark wicket events.
    """
    connection = _get_connection()
    try:
        frame = pd.read_sql_query(
            """
            WITH innings1 AS (
                SELECT match_id, SUM(total_runs) AS target
                FROM deliveries
                WHERE innings = 1 AND is_super_over = 0
                GROUP BY match_id
            ),
            chase AS (
                SELECT d.match_id, d.over_number, d.delivery_in_over,
                       bt.team_name AS batting_team, bw.team_name AS bowling_team,
                       d.total_runs, d.is_wicket, d.is_legal_ball
                FROM deliveries d
                JOIN teams bt ON bt.team_id = d.batting_team_id
                JOIN teams bw ON bw.team_id = d.bowling_team_id
                WHERE d.match_id = ? AND d.innings = 2 AND d.is_super_over = 0
            ),
            cumulative AS (
                SELECT c.*,
                       SUM(c.total_runs) OVER (ORDER BY c.over_number, c.delivery_in_over) AS cum_runs,
                       SUM(c.is_wicket) OVER (ORDER BY c.over_number, c.delivery_in_over) AS cum_wickets,
                       SUM(c.is_legal_ball) OVER (ORDER BY c.over_number, c.delivery_in_over) AS cum_legal_balls
                FROM chase c
            ),
            match_facts AS (
                SELECT m.match_id, m.season_year, m.date, v.venue,
                       t1.team_name AS team1, t2.team_name AS team2,
                       w.team_name AS winner, i.target
                FROM matches m
                JOIN venues v ON v.venue_id = m.venue_id
                JOIN teams t1 ON t1.team_id = m.team1_id
                JOIN teams t2 ON t2.team_id = m.team2_id
                LEFT JOIN teams w ON w.team_id = m.winner_id
                JOIN innings1 i ON i.match_id = m.match_id
                WHERE m.match_id = ? AND m.result_type = 'normal'
            ),
            mf AS (
                SELECT c.match_id, c.over_number, c.delivery_in_over,
                       c.batting_team, c.bowling_team, c.total_runs, c.is_wicket,
                       c.is_legal_ball,
                       f.season_year, f.date, f.venue, f.team1, f.team2,
                       f.winner, f.target,
                       f.target - c.cum_runs AS runs_needed,
                       120 - c.cum_legal_balls AS balls_left,
                       10 - c.cum_wickets AS wickets_in_hand,
                       (f.target - c.cum_runs) / MAX((120 - c.cum_legal_balls) / 6.0, 0.1)
                           AS required_run_rate,
                       c.cum_runs / MAX(c.cum_legal_balls / 6.0, 0.1) AS current_run_rate
                FROM cumulative c
                JOIN match_facts f ON f.match_id = c.match_id
            )
            SELECT * FROM mf ORDER BY over_number, delivery_in_over
            """,
            connection,
            params=(match_id, match_id),
        )
    finally:
        pass  # cached resource; Streamlit manages the connection lifecycle

    if frame.empty:
        return frame

    frame["chase_win"] = (frame["batting_team"] == frame["winner"]).astype(int)
    frame["runs_last_12_balls"] = _runs_last_12_single(
        frame["total_runs"], frame["is_legal_ball"]
    )

    columns = [
        "match_id", "season_year", "date", "venue", "team1", "team2",
        "batting_team", "bowling_team", "winner", "target",
        "runs_needed", "balls_left", "wickets_in_hand",
        "required_run_rate", "current_run_rate", "runs_last_12_balls",
        "chase_win", "over_number", "delivery_in_over", "total_runs",
        "is_wicket", "is_legal_ball",
    ]
    return frame[columns]


def overs_to_balls(overs_text: str) -> int:
    """Convert an ``overs.completed`` label (e.g. ``12.3``) to legal balls."""
    overs_text = str(overs_text).strip()
    if "." in overs_text:
        over_part, ball_part = overs_text.split(".", 1)
        balls = int(over_part) * 6 + int(ball_part)
    else:
        balls = int(overs_text) * 6
    return balls


def balls_to_overs(balls: int) -> str:
    """Convert legal balls to an ``overs.completed`` label (e.g. ``12.3``)."""
    overs = balls // 6
    ball_in_over = balls % 6
    return f"{overs}.{ball_in_over}"
