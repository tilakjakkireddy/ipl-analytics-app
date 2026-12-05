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


def write_app_database(
    matches: pd.DataFrame,
    deliveries: pd.DataFrame,
    teams: pd.DataFrame,
    venues: pd.DataFrame,
    players: pd.DataFrame,
    wicket_types: pd.DataFrame,
) -> None:
    """Write the compact tables to data/app/ipl_app.db."""
    connection = sqlite3.connect(APP_DATA_PATH)
    try:
        tables = {
            "matches": matches,
            "deliveries": deliveries,
            "teams": teams[["team_id", "team_name"]],
            "venues": venues[["venue_id", "venue", "city"]],
            "players": players[["player_id", "player_name"]],
            "wicket_types": wicket_types,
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
            """
        )
        connection.commit()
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
        "",
        "## 2. Tables",
        "",
        markdown_table(rows),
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

    write_app_database(
        compact_matches,
        compact_deliveries,
        teams,
        venues,
        players,
        wicket_types,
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
    write_app_data_doc(table_counts, app_size_mb, full_size_mb)

    print(f"Built {APP_DATA_PATH} ({app_size_mb:.1f} MB)")
    print(f"Full database: {full_size_mb:.1f} MB")
    for name, count in table_counts.items():
        print(f"  {name:14s} {count:>8,} rows")
    print(f"Wrote dataset notes to {APP_DATA_DOC}")


if __name__ == "__main__":
    main()
