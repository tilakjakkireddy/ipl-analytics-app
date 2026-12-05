"""Build the SQLite analytics database from the clean IPL data.

Run after cleaning:
    python -m src.build_database

Inputs:
    data/clean/ipl_ball_by_ball.csv
    data/raw/matches/*_info.csv

Outputs:
    data/ipl.db
    docs/database_schema.md
"""

from __future__ import annotations

import pandas as pd
from sqlalchemy import (
    Column,
    Date,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    event,
    func,
    select,
)

from src.config import (
    CLEAN_DATA_PATH,
    DATABASE_SCHEMA_DOC,
    DB_PATH,
    MATCHES_DIR,
    ensure_directories,
)
from src.match_info import NONE, load_match_info
from src.reporting import markdown_table

# Dismissals that are not credited to the bowler.
NON_BOWLER_DISMISSALS = ("run out", "obstructing the field", "retired hurt")

METADATA = MetaData()

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

TEAMS = Table(
    "teams",
    METADATA,
    Column("team_id", Integer, primary_key=True),
    Column("team_name", String, nullable=False, unique=True),
    Column("first_season", Integer, nullable=False),
    Column("last_season", Integer, nullable=False),
    Column("matches_played", Integer, nullable=False),
    Column("wins", Integer, nullable=False),
)

VENUES = Table(
    "venues",
    METADATA,
    Column("venue_id", Integer, primary_key=True),
    Column("venue", String, nullable=False, unique=True),
    Column("city", String, nullable=False),
    Column("first_season", Integer, nullable=False),
    Column("last_season", Integer, nullable=False),
    Column("matches_played", Integer, nullable=False),
)

MATCHES = Table(
    "matches",
    METADATA,
    Column("match_id", Integer, primary_key=True),
    Column("season", String, nullable=False),
    Column("season_year", Integer, nullable=False),
    Column("date", Date, nullable=False),
    Column("venue", String, ForeignKey("venues.venue"), nullable=False),
    Column("city", String, nullable=False),
    Column("team1", String, nullable=False),
    Column("team2", String, nullable=False),
    Column("toss_winner", String, nullable=False),
    Column("toss_decision", String, nullable=False),
    Column("winner", String, nullable=False),
    Column("result", String, nullable=False),
    Column("result_type", String, nullable=False),
    Column("result_margin", Integer, nullable=True),
    Column("margin_type", String, nullable=False),
    Column("method", String, nullable=False),
    Column("player_of_match", String, nullable=False),
    Column("match_number", Integer, nullable=True),
    Index("idx_matches_season", "season"),
    Index("idx_matches_season_year", "season_year"),
    Index("idx_matches_venue", "venue"),
)

PLAYERS = Table(
    "players",
    METADATA,
    Column("player_id", Integer, primary_key=True),
    Column("player_name", String, nullable=False, unique=True),
    Column("matches_played", Integer, nullable=False),
    Column("runs_scored", Integer, nullable=False),
    Column("balls_faced", Integer, nullable=False),
    Column("wickets_taken", Integer, nullable=False),
    Column("balls_bowled", Integer, nullable=False),
    Column("runs_conceded", Integer, nullable=False),
)

DELIVERIES = Table(
    "deliveries",
    METADATA,
    Column("delivery_id", Integer, primary_key=True),
    Column("match_id", Integer, ForeignKey("matches.match_id"), nullable=False),
    Column("innings", Integer, nullable=False),
    Column("over_number", Integer, nullable=False),
    Column("delivery_in_over", Integer, nullable=False),
    Column("ball", String, nullable=False),
    Column("batting_team", String, nullable=False),
    Column("bowling_team", String, nullable=False),
    Column("batter", String, nullable=False),
    Column("bowler", String, nullable=False),
    Column("runs_off_bat", Integer, nullable=False),
    Column("extras", Integer, nullable=False),
    Column("total_runs", Integer, nullable=False),
    Column("is_wicket", Integer, nullable=False),
    Column("wicket_type", String, nullable=False),
    Column("player_dismissed", String, nullable=False),
    Column("is_legal_ball", Integer, nullable=False),
    Column("is_wide", Integer, nullable=False),
    Column("is_no_ball", Integer, nullable=False),
    Column("is_super_over", Integer, nullable=False),
    Column("is_boundary", Integer, nullable=False),
    Column("bowler_runs", Integer, nullable=False),
    Column("is_dot_ball", Integer, nullable=False),
    Index("idx_deliveries_match", "match_id"),
    Index("idx_deliveries_batter", "batter"),
    Index("idx_deliveries_bowler", "bowler"),
)


# ---------------------------------------------------------------------------
# Table builders
# ---------------------------------------------------------------------------


def _to_int(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Convert boolean columns to SQLite-friendly 0/1 integers."""
    for column in columns:
        frame[column] = frame[column].astype(int)
    return frame


def prepare_matches(matches: pd.DataFrame) -> pd.DataFrame:
    """Convert the match-info frame to database types."""
    frame = matches.copy()
    frame["date"] = pd.to_datetime(frame["date"]).dt.date
    frame["match_number"] = frame["match_number"].astype(object).where(
        frame["match_number"].notna(), None
    )
    return frame


def prepare_deliveries(clean: pd.DataFrame) -> pd.DataFrame:
    """Select delivery columns and add the analysis flags used by the SQL files."""
    frame = clean.copy()

    # A legal ball is neither a wide nor a no-ball (byes/leg-byes are legal).
    frame["is_legal_ball"] = (~frame["is_wide"] & ~frame["is_no_ball"]).astype(int)

    # Boundary runs exclude fours scored via overthrows (non_boundary).
    frame["is_boundary"] = (
        frame["runs_off_bat"].isin([4, 6]) & ~frame["non_boundary"]
    ).astype(int)

    # Runs charged to the bowler exclude byes and leg-byes.
    frame["bowler_runs"] = frame["runs_off_bat"] + frame["wides"] + frame["noballs"]

    # A dot ball is a legal ball with no runs charged to the bowler.
    frame["is_dot_ball"] = (
        (frame["is_legal_ball"] == 1) & (frame["bowler_runs"] == 0)
    ).astype(int)

    columns = [
        "match_id",
        "innings",
        "over_number",
        "delivery_in_over",
        "ball",
        "batting_team",
        "bowling_team",
        "striker",
        "bowler",
        "runs_off_bat",
        "extras",
        "total_runs",
        "is_wicket",
        "wicket_type",
        "player_dismissed",
        "is_legal_ball",
        "is_wide",
        "is_no_ball",
        "is_super_over",
        "is_boundary",
        "bowler_runs",
        "is_dot_ball",
    ]
    frame = frame[columns].rename(columns={"striker": "batter"})
    frame.insert(0, "delivery_id", range(1, len(frame) + 1))
    return _to_int(
        frame,
        [
            "is_wicket",
            "is_legal_ball",
            "is_wide",
            "is_no_ball",
            "is_super_over",
            "is_boundary",
            "is_dot_ball",
        ],
    )


def build_teams(matches: pd.DataFrame) -> pd.DataFrame:
    """Summarise every franchise from its match appearances."""
    appearances = pd.concat(
        [
            matches[["season_year", "team1"]].rename(columns={"team1": "team_name"}),
            matches[["season_year", "team2"]].rename(columns={"team2": "team_name"}),
        ],
        ignore_index=True,
    )
    summary = appearances.groupby("team_name")["season_year"].agg(
        first_season="min", last_season="max", matches_played="count"
    )
    wins = matches.loc[matches["winner"] != NONE].groupby("winner").size()
    summary["wins"] = wins.reindex(summary.index).fillna(0).astype(int)
    summary = summary.reset_index().sort_values("team_name", ignore_index=True)
    summary.insert(0, "team_id", range(1, len(summary) + 1))
    return summary


def build_venues(matches: pd.DataFrame) -> pd.DataFrame:
    """Summarise every ground from the matches played there."""
    summary = matches.groupby("venue").agg(
        first_season=("season_year", "min"),
        last_season=("season_year", "max"),
        matches_played=("match_id", "count"),
    )

    # Use the first real city label when a ground has more than one.
    cities = (
        matches.loc[matches["city"] != NONE]
        .groupby("venue")["city"]
        .first()
    )
    summary["city"] = cities.reindex(summary.index).fillna(NONE)
    summary = summary.reset_index().sort_values("venue", ignore_index=True)
    summary.insert(0, "venue_id", range(1, len(summary) + 1))
    return summary


def build_players(deliveries: pd.DataFrame) -> pd.DataFrame:
    """Summarise batting and bowling career totals for every player."""
    batter = deliveries.groupby("batter").agg(
        runs_scored=("runs_off_bat", "sum"),
        balls_faced=("is_wide", lambda values: int((values == 0).sum())),
    )
    bowler_wickets = deliveries["is_wicket"].eq(1) & ~deliveries["wicket_type"].isin(
        NON_BOWLER_DISMISSALS
    )
    bowler = deliveries.assign(bowler_wicket=bowler_wickets.astype(int)).groupby(
        "bowler"
    ).agg(
        wickets_taken=("bowler_wicket", "sum"),
        balls_bowled=("is_legal_ball", "sum"),
        runs_conceded=("bowler_runs", "sum"),
    )

    # Count a match once per player, whether they batted or bowled.
    appearances = pd.concat(
        [
            deliveries[["match_id", "batter"]].rename(columns={"batter": "player_name"}),
            deliveries[["match_id", "bowler"]].rename(columns={"bowler": "player_name"}),
        ],
        ignore_index=True,
    ).drop_duplicates()
    match_counts = appearances.groupby("player_name").size().rename("matches_played")

    players = pd.concat([batter, bowler, match_counts], axis=1).fillna(0)
    players = players.astype(int)
    players.index.name = "player_name"
    players = players.reset_index()
    players = players.sort_values("player_name", ignore_index=True)
    players.insert(0, "player_id", range(1, len(players) + 1))
    return players[
        [
            "player_id",
            "player_name",
            "matches_played",
            "runs_scored",
            "balls_faced",
            "wickets_taken",
            "balls_bowled",
            "runs_conceded",
        ]
    ]


# ---------------------------------------------------------------------------
# Database assembly
# ---------------------------------------------------------------------------


def _enable_foreign_keys(engine) -> None:
    """SQLite ignores foreign keys unless the pragma is enabled per connection."""

    @event.listens_for(engine, "connect")
    def _set_pragma(dbapi_connection, _connection_record):  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def _insert(frame: pd.DataFrame, table: Table, engine, chunksize: int = 10_000) -> None:
    """Insert a DataFrame into an existing table."""
    frame.to_sql(table.name, con=engine, if_exists="append", index=False, chunksize=chunksize)


def validate_database(engine, expected_matches: int, expected_deliveries: int) -> None:
    """Check row counts and orphan foreign keys before reporting success."""
    with engine.connect() as connection:
        matches = connection.execute(select(func.count()).select_from(MATCHES)).scalar_one()
        deliveries = connection.execute(
            select(func.count()).select_from(DELIVERIES)
        ).scalar_one()
        orphan_matches = connection.execute(
            select(func.count())
            .select_from(DELIVERIES)
            .outerjoin(MATCHES, DELIVERIES.c.match_id == MATCHES.c.match_id)
            .where(MATCHES.c.match_id.is_(None))
        ).scalar_one()

    if matches != expected_matches:
        raise ValueError(f"matches row count {matches} != expected {expected_matches}")
    if deliveries != expected_deliveries:
        raise ValueError(
            f"deliveries row count {deliveries} != expected {expected_deliveries}"
        )
    if orphan_matches:
        raise ValueError(f"{orphan_matches} deliveries reference a missing match")


def write_schema_doc(engine, matches: pd.DataFrame, clean: pd.DataFrame) -> None:
    """Write docs/database_schema.md with tables, keys, and row counts."""
    with engine.connect() as connection:
        counts = {
            "teams": connection.execute(select(func.count()).select_from(TEAMS)).scalar_one(),
            "venues": connection.execute(select(func.count()).select_from(VENUES)).scalar_one(),
            "matches": connection.execute(select(func.count()).select_from(MATCHES)).scalar_one(),
            "players": connection.execute(select(func.count()).select_from(PLAYERS)).scalar_one(),
            "deliveries": connection.execute(
                select(func.count()).select_from(DELIVERIES)
            ).scalar_one(),
        }

    table_rows = pd.DataFrame(
        [
            ("teams", "One row per franchise", counts["teams"], "team_id"),
            ("venues", "One row per ground", counts["venues"], "venue_id"),
            ("matches", "One row per IPL match", counts["matches"], "match_id"),
            ("players", "One row per player with batting/bowling stats", counts["players"], "player_id"),
            ("deliveries", "One row per ball", counts["deliveries"], "delivery_id"),
        ],
        columns=["table", "purpose", "rows", "primary_key"],
    )

    lines = [
        "# IPL Database Schema",
        "",
        "> Generated by `python -m src.build_database`.",
        "",
        f"**Database file:** `{DB_PATH.relative_to(DB_PATH.parents[1]).as_posix()}` "
        "(git-ignored; rebuild from the clean CSV).",
        "",
        "## 1. Tables",
        "",
        markdown_table(table_rows),
        "",
        "## 2. Relationships",
        "",
        "```text",
        "venues.venue          1 ---- * matches.venue",
        "matches.match_id      1 ---- * deliveries.match_id",
        "teams and players are lookup tables (team names are validated, not enforced",
        "with a foreign key, because a match can have no winner).",
        "```",
        "",
        "## 3. Columns",
        "",
        "### matches",
        "",
        "- `match_id` - Cricsheet match identifier (primary key).",
        "- `season` - Cricsheet season label, e.g. `2007/08`.",
        "- `season_year` - calendar year of the match.",
        "- `date` - match date (first day when the source lists a reserve day).",
        "- `venue` - canonical ground name (foreign key to `venues`).",
        "- `city` - host city, or `none` when the source omits it.",
        "- `team1`, `team2` - the two franchises.",
        "- `toss_winner`, `toss_decision` - toss result (`bat` or `field`).",
        "- `winner` - winning franchise (including super-over winners), or `none` for a no-result.",
        "- `result` - text summary, e.g. `won by 5 wickets` or `won in super over`.",
        "- `result_type` - `normal`, `tie_so` (decided by super over), or `no_result`.",
        "- `result_margin` - run or wicket margin for normal results.",
        "- `margin_type` - `runs`, `wickets`, `super_over`, or `none`.",
        "- `method` - `D/L` when the Duckworth-Lewis method applied, else `none`.",
        "- `player_of_match`, `match_number` - award and tournament match number.",
        "",
        "### deliveries",
        "",
        "- `delivery_id` - surrogate primary key.",
        "- `match_id` - foreign key to `matches.match_id`.",
        "- `innings` - 1 or 2 (3-6 are super overs).",
        "- `over_number`, `delivery_in_over`, `ball` - over and ball labels.",
        "- `batting_team`, `bowling_team`, `batter`, `bowler` - participants.",
        "- `runs_off_bat`, `extras`, `total_runs` - run accounting.",
        "- `is_wicket`, `wicket_type`, `player_dismissed` - dismissal details.",
        "- `is_legal_ball` - 1 when the ball is neither a wide nor a no-ball.",
        "- `is_wide`, `is_no_ball`, `is_super_over` - delivery flags.",
        "- `is_boundary` - 1 for a four or six, excluding overthrow fours.",
        "- `bowler_runs` - runs charged to the bowler (excludes byes/leg-byes).",
        "- `is_dot_ball` - 1 for a legal ball with zero runs charged to the bowler.",
        "",
        "### teams / venues / players",
        "",
        "- `teams` - season span, matches played, and wins per franchise.",
        "- `venues` - city, season span, and matches hosted per ground.",
        "- `players` - matches played, runs, balls faced, wickets, balls bowled, "
        "runs conceded. Wickets exclude run outs and obstructing the field.",
        "",
        "## 4. Indexes",
        "",
        "- `matches`: `season`, `season_year`, `venue`.",
        "- `deliveries`: `match_id`, `batter`, `bowler`.",
        "",
        "## 5. Validation",
        "",
        f"- {counts['matches']:,} matches match the {len(matches):,} match-info files.",
        f"- {counts['deliveries']:,} deliveries match the {len(clean):,} clean rows.",
        "- No delivery references a missing match.",
        "- `match_id` is unique in `matches`.",
        "- Every `tie_so` match has a recorded super-over winner.",
        "- Win-percentage queries exclude `no_result` matches from the denominator.",
        "",
    ]
    DATABASE_SCHEMA_DOC.write_text("\n".join(lines), encoding="utf-8")


def build_database() -> None:
    """Build every table, validate it, and write the schema document."""
    ensure_directories()

    print(f"Loading clean deliveries from {CLEAN_DATA_PATH}")
    clean = pd.read_csv(
        CLEAN_DATA_PATH,
        parse_dates=["start_date"],
        dtype={
            "season": "string",
            "ball": "string",
            "actual_delivery": "string",
        },
        low_memory=False,
    )
    print(f"Loading match info from {MATCHES_DIR}")
    matches = load_match_info()

    engine = create_engine(f"sqlite:///{DB_PATH.as_posix()}")
    _enable_foreign_keys(engine)

    # Rebuild the generated database from scratch on every run.
    METADATA.drop_all(engine)
    METADATA.create_all(engine)

    teams = build_teams(matches)
    venues = build_venues(matches)
    delivery_frame = prepare_deliveries(clean)
    players = build_players(delivery_frame)

    print(f"Inserting {len(teams):,} teams, {len(venues):,} venues, {len(matches):,} matches")
    _insert(teams, TEAMS, engine)
    _insert(venues, VENUES, engine)
    _insert(prepare_matches(matches), MATCHES, engine)

    print(f"Inserting {len(players):,} players and {len(clean):,} deliveries")
    _insert(players, PLAYERS, engine)
    _insert(delivery_frame, DELIVERIES, engine)

    validate_database(engine, expected_matches=len(matches), expected_deliveries=len(clean))
    write_schema_doc(engine, matches, clean)
    engine.dispose()

    size_mb = DB_PATH.stat().st_size / (1024 * 1024)
    print(
        f"Built {DB_PATH} ({size_mb:.1f} MB)\n"
        f"Matches: {len(matches):,}; Deliveries: {len(clean):,}; "
        f"Teams: {len(teams)}; Venues: {len(venues)}; Players: {len(players):,}"
    )
    print(f"Wrote schema documentation to {DATABASE_SCHEMA_DOC}")


if __name__ == "__main__":
    build_database()
