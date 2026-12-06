"""Build a compact SQLite database for the Streamlit app.

Streamlit Cloud has about 1 GB of RAM and GitHub rejects files over 100 MB, so
the app uses integer IDs and only the columns the dashboard needs.

Run after building the full database:
    python -m src.build_app_data

Inputs:
    data/ipl.db

Outputs:
    data/app/ipl_app.db  (tracked by git, target < 50 MB)
    docs/app_data.md
"""

from __future__ import annotations

import sqlite3

import pandas as pd

from src.cleaning_rules import NON_BOWLER_DISMISSALS
from src.config import APP_DATA_PATH, DB_PATH, DOCS_DIR, ensure_directories
from src.reporting import markdown_table

MAX_SIZE_MB = 50.0
APP_DATA_DOC = DOCS_DIR / "app_data.md"


def _load_table(connection: sqlite3.Connection, table: str) -> pd.DataFrame:
    """Read one table from the full database."""
    return pd.read_sql_query(f"SELECT * FROM {table}", connection)


def _id_map(frame: pd.DataFrame, id_column: str, name_column: str) -> dict[str, int]:
    """Build a name -> integer ID lookup."""
    return dict(zip(frame[name_column], frame[id_column]))


def build_matches(matches: pd.DataFrame, teams: pd.DataFrame, venues: pd.DataFrame) -> pd.DataFrame:
    """Replace long text labels in matches with compact integer IDs."""
    team_ids = _id_map(teams, "team_id", "team_name")
    venue_ids = _id_map(venues, "venue_id", "venue")

    compact = pd.DataFrame(
        {
            "match_id": matches["match_id"].astype("int32"),
            "season": matches["season"],
            "season_year": matches["season_year"].astype("int16"),
            "date": matches["date"],
            "venue_id": matches["venue"].map(venue_ids).astype("int16"),
            "city": matches["city"],
            "team1_id": matches["team1"].map(team_ids).astype("int8"),
            "team2_id": matches["team2"].map(team_ids).astype("int8"),
            "toss_winner_id": matches["toss_winner"].map(team_ids).astype("int8"),
            "toss_decision": matches["toss_decision"],
            "winner_id": matches["winner"].map(team_ids).fillna(0).astype("int8"),
            "result_type": matches["result_type"],
            "result_margin": matches["result_margin"].astype("Int16"),
            "margin_type": matches["margin_type"],
            "method": matches["method"],
        }
    )
    return compact


def build_deliveries(
    deliveries: pd.DataFrame,
    players: pd.DataFrame,
    teams: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Replace player and team names with integer IDs and drop unused columns."""
    player_ids = _id_map(players, "player_id", "player_name")
    team_ids = _id_map(teams, "team_id", "team_name")

    # 0 means "not applicable" so the lookup can stay non-null.
    wicket_types = (
        deliveries["wicket_type"].drop_duplicates().sort_values().reset_index(drop=True)
    )
    wicket_ids = {name: index for index, name in enumerate(wicket_types)}

    compact = pd.DataFrame(
        {
            "match_id": deliveries["match_id"].astype("int32"),
            "innings": deliveries["innings"].astype("int8"),
            "over_number": deliveries["over_number"].astype("int8"),
            "delivery_in_over": deliveries["delivery_in_over"].astype("int8"),
            "batting_team_id": deliveries["batting_team"].map(team_ids).astype("int8"),
            "bowling_team_id": deliveries["bowling_team"].map(team_ids).astype("int8"),
            "batter_id": deliveries["batter"].map(player_ids).astype("int16"),
            "bowler_id": deliveries["bowler"].map(player_ids).astype("int16"),
            "dismissed_player_id": deliveries["player_dismissed"]
            .map(player_ids)
            .fillna(0)
            .astype("int16"),
            "runs_off_bat": deliveries["runs_off_bat"].astype("int8"),
            "extras": deliveries["extras"].astype("int8"),
            "total_runs": deliveries["total_runs"].astype("int8"),
            "is_wicket": deliveries["is_wicket"].astype("int8"),
            "wicket_type_id": deliveries["wicket_type"].map(wicket_ids).astype("int8"),
            "is_legal_ball": deliveries["is_legal_ball"].astype("int8"),
            "is_boundary": deliveries["is_boundary"].astype("int8"),
            "is_wide": deliveries["is_wide"].astype("int8"),
            "is_no_ball": deliveries["is_no_ball"].astype("int8"),
            "is_super_over": deliveries["is_super_over"].astype("int8"),
            "is_dot_ball": deliveries["is_dot_ball"].astype("int8"),
            "bowler_runs": deliveries["bowler_runs"].astype("int8"),
        }
    )

    lookup = pd.DataFrame(
        {
            "wicket_type_id": range(len(wicket_types)),
            "wicket_type": wicket_types,
        }
    )
    return compact, lookup


# ---------------------------------------------------------------------------
# Precomputed preview aggregates
# ---------------------------------------------------------------------------
# The preview engine must answer in under a second on Streamlit Cloud, so the
# heavy group-bys run once here and are stored as small indexed tables.


def _add_wicket_names(
    deliveries: pd.DataFrame, wicket_types: pd.DataFrame
) -> pd.DataFrame:
    """Attach the readable wicket type to compact deliveries."""
    mapping = dict(zip(wicket_types["wicket_type_id"], wicket_types["wicket_type"]))
    frame = deliveries.copy()
    frame["wicket_type"] = frame["wicket_type_id"].map(mapping)
    return frame


def _batting_positions(deliveries: pd.DataFrame) -> pd.DataFrame:
    """Return each batter's position (1 = opener) in every innings."""
    work = deliveries[["match_id", "innings", "batter_id"]].copy()
    work["seq"] = range(len(work))
    first = work.groupby(["match_id", "innings", "batter_id"], as_index=False)[
        "seq"
    ].min()
    first["batting_position"] = (
        first.groupby(["match_id", "innings"])["seq"].rank(method="first").astype("int16")
    )
    return first


def _batting_stats(frame: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """Aggregate batting stats for the given grouping keys."""
    work = frame.copy()
    work["is_non_wide"] = (work["is_wide"] == 0).astype("int8")
    work["is_batter_dismissal"] = (
        (work["is_wicket"] == 1) & (work["dismissed_player_id"] == work["batter_id"])
    ).astype("int8")
    work["is_six"] = (
        (work["is_boundary"] == 1) & (work["runs_off_bat"] == 6)
    ).astype("int8")
    work["is_batter_dot"] = (
        (work["is_wide"] == 0) & (work["runs_off_bat"] == 0)
    ).astype("int8")
    work["innings_key"] = work["match_id"].astype("int64") * 10 + work["innings"]
    return (
        work.groupby(keys, observed=True)
        .agg(
            matches=("match_id", "nunique"),
            innings=("innings_key", "nunique"),
            runs=("runs_off_bat", "sum"),
            balls_faced=("is_non_wide", "sum"),
            dismissals=("is_batter_dismissal", "sum"),
            boundaries=("is_boundary", "sum"),
            sixes=("is_six", "sum"),
            dot_balls=("is_batter_dot", "sum"),
        )
        .reset_index()
    )


def _bowling_stats(frame: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """Aggregate bowling stats for the given grouping keys."""
    work = frame.copy()
    work["is_bowler_wicket"] = (
        (work["is_wicket"] == 1)
        & (~work["wicket_type"].isin(NON_BOWLER_DISMISSALS))
    ).astype("int8")
    work["innings_key"] = work["match_id"].astype("int64") * 10 + work["innings"]
    return (
        work.groupby(keys, observed=True)
        .agg(
            matches=("match_id", "nunique"),
            innings=("innings_key", "nunique"),
            legal_balls=("is_legal_ball", "sum"),
            runs_conceded=("bowler_runs", "sum"),
            wickets=("is_bowler_wicket", "sum"),
            dot_balls=("is_dot_ball", "sum"),
        )
        .reset_index()
    )


def _combine_batting_bowling(
    batting: pd.DataFrame, bowling: pd.DataFrame, keys: list[str]
) -> pd.DataFrame:
    """Outer-join batting and bowling aggregates and fill missing counts."""
    batting = batting.rename(
        columns={
            "matches": "matches_bat",
            "innings": "innings_bat",
            "dot_balls": "dot_balls_bat",
        }
    )
    bowling = bowling.rename(
        columns={
            "matches": "matches_bowl",
            "innings": "innings_bowl",
            "dot_balls": "dot_balls_bowl",
        }
    )
    combined = batting.merge(bowling, on=keys, how="outer")
    count_columns = [
        "matches_bat",
        "innings_bat",
        "runs",
        "balls_faced",
        "dismissals",
        "boundaries",
        "sixes",
        "dot_balls_bat",
        "matches_bowl",
        "innings_bowl",
        "legal_balls",
        "runs_conceded",
        "wickets",
        "dot_balls_bowl",
    ]
    combined[count_columns] = combined[count_columns].fillna(0)
    combined["batted"] = (combined["innings_bat"] > 0).astype("int8")
    combined["bowled"] = (combined["innings_bowl"] > 0).astype("int8")
    return combined


def build_agg_player_match(
    deliveries: pd.DataFrame,
    matches: pd.DataFrame,
    wicket_types: pd.DataFrame,
) -> pd.DataFrame:
    """Per-player, per-match totals used for recent-form queries."""
    frame = _add_wicket_names(deliveries, wicket_types)
    positions = _batting_positions(frame)
    match_position = positions.groupby(["match_id", "batter_id"], as_index=False)[
        "batting_position"
    ].min()

    batting = _batting_stats(frame, ["match_id", "batter_id", "batting_team_id"])
    batting = batting.rename(
        columns={"batter_id": "player_id", "batting_team_id": "team_id"}
    ).merge(
        match_position.rename(columns={"batter_id": "player_id"}),
        on=["match_id", "player_id"],
        how="left",
    )
    bowling = _bowling_stats(frame, ["match_id", "bowler_id", "bowling_team_id"])
    bowling = bowling.rename(
        columns={"bowler_id": "player_id", "bowling_team_id": "team_id"}
    )

    combined = _combine_batting_bowling(batting, bowling, ["match_id", "player_id", "team_id"])
    combined = combined.merge(
        matches[["match_id", "season_year", "date"]], on="match_id", how="left"
    )
    combined["batting_position"] = combined["batting_position"].astype("float32")
    combined["season_year"] = combined["season_year"].astype("int16")
    combined["match_id"] = combined["match_id"].astype("int32")
    combined["player_id"] = combined["player_id"].astype("int16")
    combined["team_id"] = combined["team_id"].astype("int8")
    for column in [
        "matches_bat",
        "innings_bat",
        "matches_bowl",
        "innings_bowl",
        "dismissals",
        "wickets",
    ]:
        combined[column] = combined[column].astype("int16")
    for column in [
        "runs",
        "balls_faced",
        "boundaries",
        "sixes",
        "dot_balls_bat",
        "legal_balls",
        "runs_conceded",
        "dot_balls_bowl",
    ]:
        combined[column] = combined[column].astype("int32")
    return combined[
        [
            "player_id",
            "match_id",
            "team_id",
            "season_year",
            "date",
            "batted",
            "bowled",
            "batting_position",
            "runs",
            "balls_faced",
            "dismissals",
            "boundaries",
            "sixes",
            "dot_balls_bat",
            "legal_balls",
            "runs_conceded",
            "wickets",
            "dot_balls_bowl",
        ]
    ]


def _aggregate_player_period(
    player_match: pd.DataFrame, keys: list[str]
) -> pd.DataFrame:
    """Sum per-match rows into season or career totals."""
    work = player_match.copy()
    work["position_weight"] = work["batting_position"].fillna(0) * work["batted"]
    work["position_innings"] = (
        work["batting_position"].notna() & (work["batted"] == 1)
    ).astype("int16")
    grouped = (
        work.groupby(keys, observed=True)
        .agg(
            matches=("match_id", "nunique"),
            innings_batted=("batted", "sum"),
            innings_bowled=("bowled", "sum"),
            runs=("runs", "sum"),
            balls_faced=("balls_faced", "sum"),
            dismissals=("dismissals", "sum"),
            boundaries=("boundaries", "sum"),
            sixes=("sixes", "sum"),
            dot_balls_bat=("dot_balls_bat", "sum"),
            legal_balls=("legal_balls", "sum"),
            runs_conceded=("runs_conceded", "sum"),
            wickets=("wickets", "sum"),
            dot_balls_bowl=("dot_balls_bowl", "sum"),
            position_weight=("position_weight", "sum"),
            position_innings=("position_innings", "sum"),
        )
        .reset_index()
    )
    grouped["batting_position"] = (
        grouped["position_weight"]
        / grouped["position_innings"].where(grouped["position_innings"] > 0)
    ).round(2)
    grouped = grouped.drop(columns=["position_weight", "position_innings"])
    for column in ["matches", "innings_batted", "innings_bowled", "dismissals", "wickets"]:
        grouped[column] = grouped[column].astype("int16")
    for column in [
        "runs",
        "balls_faced",
        "boundaries",
        "sixes",
        "dot_balls_bat",
        "legal_balls",
        "runs_conceded",
        "dot_balls_bowl",
    ]:
        grouped[column] = grouped[column].astype("int32")
    grouped["batting_position"] = grouped["batting_position"].astype("float32")
    return grouped


def build_agg_player_season(player_match: pd.DataFrame) -> pd.DataFrame:
    """Season totals per player and team."""
    grouped = _aggregate_player_period(
        player_match, ["player_id", "team_id", "season_year"]
    )
    grouped["season_year"] = grouped["season_year"].astype("int16")
    grouped["player_id"] = grouped["player_id"].astype("int16")
    grouped["team_id"] = grouped["team_id"].astype("int8")
    return grouped


def build_agg_player_career(player_match: pd.DataFrame) -> pd.DataFrame:
    """Career totals per player."""
    grouped = _aggregate_player_period(player_match, ["player_id"])
    grouped["player_id"] = grouped["player_id"].astype("int16")
    return grouped


def build_agg_player_venue(
    deliveries: pd.DataFrame,
    matches: pd.DataFrame,
    wicket_types: pd.DataFrame,
) -> pd.DataFrame:
    """Batting and bowling totals per player at each venue."""
    frame = _add_wicket_names(deliveries, wicket_types).merge(
        matches[["match_id", "venue_id"]], on="match_id", how="left"
    )
    batting = _batting_stats(frame, ["batter_id", "venue_id"]).rename(
        columns={"batter_id": "player_id"}
    )
    bowling = _bowling_stats(frame, ["bowler_id", "venue_id"]).rename(
        columns={"bowler_id": "player_id"}
    )
    combined = _combine_batting_bowling(batting, bowling, ["player_id", "venue_id"])
    combined["player_id"] = combined["player_id"].astype("int16")
    combined["venue_id"] = combined["venue_id"].astype("int16")
    return combined


def build_agg_player_team(
    deliveries: pd.DataFrame,
    wicket_types: pd.DataFrame,
) -> pd.DataFrame:
    """Batting and bowling totals per player against each opponent."""
    frame = _add_wicket_names(deliveries, wicket_types)
    batting = _batting_stats(frame, ["batter_id", "bowling_team_id"]).rename(
        columns={"batter_id": "player_id", "bowling_team_id": "opponent_team_id"}
    )
    bowling = _bowling_stats(frame, ["bowler_id", "batting_team_id"]).rename(
        columns={"bowler_id": "player_id", "batting_team_id": "opponent_team_id"}
    )
    combined = _combine_batting_bowling(
        batting, bowling, ["player_id", "opponent_team_id"]
    )
    combined["player_id"] = combined["player_id"].astype("int16")
    combined["opponent_team_id"] = combined["opponent_team_id"].astype("int8")
    return combined


def build_agg_batter_bowler(
    deliveries: pd.DataFrame,
    wicket_types: pd.DataFrame,
) -> pd.DataFrame:
    """Head-to-head totals for every batter-bowler pair."""
    frame = _add_wicket_names(deliveries, wicket_types)
    frame["is_non_wide"] = (frame["is_wide"] == 0).astype("int8")
    frame["is_bowler_dismissal"] = (
        (frame["is_wicket"] == 1)
        & (frame["dismissed_player_id"] == frame["batter_id"])
        & (~frame["wicket_type"].isin(NON_BOWLER_DISMISSALS))
    ).astype("int8")
    frame["is_six"] = (
        (frame["is_boundary"] == 1) & (frame["runs_off_bat"] == 6)
    ).astype("int8")
    frame["is_batter_dot"] = (
        (frame["is_wide"] == 0) & (frame["runs_off_bat"] == 0)
    ).astype("int8")
    grouped = (
        frame.groupby(["batter_id", "bowler_id"], observed=True)
        .agg(
            deliveries=("match_id", "size"),
            balls=("is_non_wide", "sum"),
            runs=("runs_off_bat", "sum"),
            dismissals=("is_bowler_dismissal", "sum"),
            boundaries=("is_boundary", "sum"),
            sixes=("is_six", "sum"),
            dot_balls=("is_batter_dot", "sum"),
        )
        .reset_index()
    )
    grouped["batter_id"] = grouped["batter_id"].astype("int16")
    grouped["bowler_id"] = grouped["bowler_id"].astype("int16")
    for column in ["deliveries", "balls", "runs", "dismissals", "boundaries", "sixes", "dot_balls"]:
        grouped[column] = grouped[column].astype("int32")
    return grouped


def build_agg_player_phase(
    deliveries: pd.DataFrame,
    wicket_types: pd.DataFrame,
) -> pd.DataFrame:
    """Batting and bowling totals per player in each match phase."""
    frame = _add_wicket_names(deliveries, wicket_types)
    frame["phase"] = "death"
    frame.loc[frame["over_number"] <= 15, "phase"] = "middle"
    frame.loc[frame["over_number"] <= 6, "phase"] = "powerplay"

    batting = _batting_stats(frame, ["batter_id", "phase"]).rename(
        columns={"batter_id": "player_id"}
    )
    bowling = _bowling_stats(frame, ["bowler_id", "phase"]).rename(
        columns={"bowler_id": "player_id"}
    )
    combined = _combine_batting_bowling(batting, bowling, ["player_id", "phase"])
    combined["player_id"] = combined["player_id"].astype("int16")
    return combined


def build_agg_venue(
    deliveries: pd.DataFrame,
    matches: pd.DataFrame,
) -> pd.DataFrame:
    """Innings averages and chase outcomes per venue for fast previews."""
    scores = (
        deliveries[deliveries["innings"].isin([1, 2])]
        .groupby(["match_id", "innings"], as_index=False)["total_runs"]
        .sum()
        .merge(matches[["match_id", "venue_id"]], on="match_id", how="left")
    )
    first = scores[scores["innings"] == 1]
    second = scores[scores["innings"] == 2]

    venue = first.groupby("venue_id").agg(
        matches=("match_id", "nunique"),
        avg_first_innings=("total_runs", "mean"),
        lowest_first_innings=("total_runs", "min"),
        highest_first_innings=("total_runs", "max"),
    )
    venue = venue.join(
        second.groupby("venue_id").agg(avg_second_innings=("total_runs", "mean")),
        how="outer",
    )

    chases = (
        deliveries[deliveries["innings"] == 2][["match_id", "batting_team_id"]]
        .drop_duplicates()
        .merge(
            matches[["match_id", "venue_id", "winner_id", "result_type"]],
            on="match_id",
            how="left",
        )
    )
    chases = chases[chases["result_type"] != "no_result"].copy()
    chases["chase_win"] = (
        chases["winner_id"] == chases["batting_team_id"]
    ).astype("int8")
    venue = venue.join(
        chases.groupby("venue_id").agg(
            chases=("match_id", "count"), chase_wins=("chase_win", "sum")
        ),
        how="left",
    )

    venue["chase_win_pct"] = (
        100.0 * venue["chase_wins"] / venue["chases"].where(venue["chases"] > 0)
    ).round(2)
    venue["avg_first_innings"] = venue["avg_first_innings"].round(1)
    venue["avg_second_innings"] = venue["avg_second_innings"].round(1)
    venue = venue.reset_index()
    venue["venue_id"] = venue["venue_id"].astype("int16")
    venue["matches"] = venue["matches"].astype("int16")
    for column in [
        "lowest_first_innings",
        "highest_first_innings",
        "chases",
        "chase_wins",
    ]:
        venue[column] = venue[column].fillna(0).astype("int16")
    return venue[
        [
            "venue_id",
            "matches",
            "avg_first_innings",
            "avg_second_innings",
            "lowest_first_innings",
            "highest_first_innings",
            "chases",
            "chase_wins",
            "chase_win_pct",
        ]
    ]




def write_app_database(
    matches: pd.DataFrame,
    deliveries: pd.DataFrame,
    teams: pd.DataFrame,
    venues: pd.DataFrame,
    players: pd.DataFrame,
    wicket_types: pd.DataFrame,
    aggregates: dict[str, pd.DataFrame],
) -> None:
    """Write the compact tables and preview aggregates to data/app/ipl_app.db."""
    connection = sqlite3.connect(APP_DATA_PATH)
    try:
        tables = {
            "matches": matches,
            "deliveries": deliveries,
            "teams": teams[["team_id", "team_name"]],
            "venues": venues[["venue_id", "venue", "city"]],
            "players": players[["player_id", "player_name"]],
            "wicket_types": wicket_types,
            **aggregates,
        }
        for name, frame in tables.items():
            frame.to_sql(name, connection, if_exists="replace", index=False)

        connection.executescript(
            """
            CREATE INDEX idx_app_matches_season ON matches (season_year);
            CREATE INDEX idx_app_matches_venue  ON matches (venue_id);
            CREATE INDEX idx_app_deliveries_match ON deliveries (match_id);
            CREATE INDEX idx_app_deliveries_batter ON deliveries (batter_id);
            CREATE INDEX idx_app_deliveries_bowler ON deliveries (bowler_id);
            CREATE INDEX idx_agg_player_match_player ON agg_player_match (player_id, date);
            CREATE INDEX idx_agg_player_match_match ON agg_player_match (match_id);
            CREATE INDEX idx_agg_player_season_team ON agg_player_season (team_id, season_year);
            CREATE INDEX idx_agg_player_season_player ON agg_player_season (player_id);
            CREATE INDEX idx_agg_player_career_player ON agg_player_career (player_id);
            CREATE INDEX idx_agg_player_venue_player ON agg_player_venue (player_id, venue_id);
            CREATE INDEX idx_agg_player_team_player ON agg_player_team (player_id, opponent_team_id);
            CREATE INDEX idx_agg_batter_bowler_batter ON agg_batter_bowler (batter_id, bowler_id);
            CREATE INDEX idx_agg_batter_bowler_bowler ON agg_batter_bowler (bowler_id, batter_id);
            CREATE INDEX idx_agg_player_phase_player ON agg_player_phase (player_id, phase);
            CREATE INDEX idx_agg_venue_venue ON agg_venue (venue_id);
            """
        )
        connection.commit()
        # Display names and photos are built separately from Cricsheet +
        # Wikidata; re-attach them so a rebuild does not lose player identity.
        from src.build_player_profiles import attach_profiles

        attach_profiles(connection)
        connection.execute("VACUUM")
        connection.commit()
    finally:
        connection.close()


def write_app_data_doc(
    tables: dict[str, int],
    app_size_mb: float,
    full_size_mb: float,
) -> None:
    """Document the compact dataset and its size budget."""
    rows = pd.DataFrame(
        [{"table": name, "rows": count} for name, count in tables.items()]
    )
    lines = [
        "# App Data (deployment dataset)",
        "",
        "> Generated by `python -m src.build_app_data`.",
        "",
        "The app uses a compact copy of the analytics database so it stays well "
        "under Streamlit Cloud's 1 GB memory limit and GitHub's 100 MB file limit.",
        "",
        "## 1. What changed",
        "",
        "- Player, team, venue, and wicket-type names are stored once in lookup "
        "tables and referenced by small integer IDs.",
        "- Only dashboard columns are kept; unused fields such as fielder names, "
        "`non_boundary`, and the raw `ball` label are dropped.",
        "- Numeric columns use the smallest practical integer widths (1 or 2 bytes).",
        "- The database is `VACUUM`ed to remove free pages.",
        "- Precomputed preview aggregates (`agg_*` tables) keep match-preview "
        "queries under about one second on Streamlit Cloud.",
        "",
        "## 2. Tables",
        "",
        markdown_table(rows),
        "",
        "### Preview aggregate tables",
        "",
        "- `agg_player_match` - per-player, per-match totals for recent form.",
        "- `agg_player_season` - season totals per player and team (XI selection).",
        "- `agg_player_career` - career totals per player (role classification).",
        "- `agg_player_venue` - batting and bowling totals per player per venue.",
        "- `agg_player_team` - batting and bowling totals per player per opponent.",
        "- `agg_batter_bowler` - head-to-head totals for every batter-bowler pair.",
        "- `agg_player_phase` - powerplay, middle, and death totals per player.",
        "- `agg_venue` - innings averages and chase outcomes per venue.",
        "- `player_profiles` - optional display name, photo URL, and credit per",
        "  player key (built by `python -m src.build_player_profiles`).",
        "",
        "## 3. Size",
        "",
        f"- Full analytics database: **{full_size_mb:.1f} MB** (git-ignored).",
        f"- Compact app database: **{app_size_mb:.1f} MB** (tracked by git).",
        f"- Deployment budget: **{MAX_SIZE_MB:.0f} MB**.",
        "",
        "## 4. Rebuild",
        "",
        "```powershell",
        "python -m src.build_database",
        "python -m src.build_app_data",
        "```",
        "",
    ]
    APP_DATA_DOC.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    if not DB_PATH.exists():
        raise FileNotFoundError(f"{DB_PATH} not found. Run python -m src.build_database first.")

    ensure_directories()
    connection = sqlite3.connect(DB_PATH)
    try:
        matches = _load_table(connection, "matches")
        deliveries = _load_table(connection, "deliveries")
        teams = _load_table(connection, "teams")
        venues = _load_table(connection, "venues")
        players = _load_table(connection, "players")
    finally:
        connection.close()

    compact_matches = build_matches(matches, teams, venues)
    compact_deliveries, wicket_types = build_deliveries(deliveries, players, teams)

    player_match = build_agg_player_match(compact_deliveries, compact_matches, wicket_types)
    aggregates = {
        "agg_player_match": player_match,
        "agg_player_season": build_agg_player_season(player_match),
        "agg_player_career": build_agg_player_career(player_match),
        "agg_player_venue": build_agg_player_venue(
            compact_deliveries, compact_matches, wicket_types
        ),
        "agg_player_team": build_agg_player_team(compact_deliveries, wicket_types),
        "agg_batter_bowler": build_agg_batter_bowler(compact_deliveries, wicket_types),
        "agg_player_phase": build_agg_player_phase(compact_deliveries, wicket_types),
        "agg_venue": build_agg_venue(compact_deliveries, compact_matches),
    }

    write_app_database(
        compact_matches,
        compact_deliveries,
        teams,
        venues,
        players,
        wicket_types,
        aggregates,
    )

    app_size_mb = APP_DATA_PATH.stat().st_size / (1024 * 1024)
    full_size_mb = DB_PATH.stat().st_size / (1024 * 1024)
    if app_size_mb > MAX_SIZE_MB:
        raise ValueError(
            f"App database is {app_size_mb:.1f} MB, above the {MAX_SIZE_MB:.0f} MB budget"
        )

    table_counts = {
        "matches": len(compact_matches),
        "deliveries": len(compact_deliveries),
        "teams": len(teams),
        "venues": len(venues),
        "players": len(players),
        "wicket_types": len(wicket_types),
    }
    table_counts.update({name: len(frame) for name, frame in aggregates.items()})
    write_app_data_doc(table_counts, app_size_mb, full_size_mb)

    print(f"Built {APP_DATA_PATH} ({app_size_mb:.1f} MB)")
    print(f"Full database: {full_size_mb:.1f} MB")
    for name, count in table_counts.items():
        print(f"  {name:14s} {count:>8,} rows")
    print(f"Wrote dataset notes to {APP_DATA_DOC}")


if __name__ == "__main__":
    main()
