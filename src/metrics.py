"""Reusable IPL metrics that read from the compact app database.

Every public function returns a pandas DataFrame and uses the same SQLite file
as the Streamlit app (`data/app/ipl_app.db`). Metric definitions are documented
in `docs/metrics_definitions.md`.

Cricket rules applied here:
- Balls faced exclude wides; no-balls count as a ball faced.
- Bowler runs exclude byes and leg-byes.
- Legal balls exclude wides and no-balls.
- Bowler wickets exclude run outs, retired hurt, retired out, and obstructing
  the field.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence

import pandas as pd

from src.cleaning_rules import NON_BOWLER_DISMISSALS
from src.config import APP_DATA_PATH, IPL_HOME_CITIES

PHASES = ("powerplay", "middle", "death")

# metric name -> sort ascending? (True means a lower value is better)
BATTER_METRICS = {
    "runs": False,
    "strike_rate": False,
    "batting_average": False,
    "boundary_pct": False,
    "sixes": False,
    "balls_faced": False,
}
BOWLER_METRICS = {
    "wickets": False,
    "economy": True,
    "bowling_average": True,
    "bowling_strike_rate": True,
    "dot_ball_pct": False,
    "legal_balls": False,
}


# ---------------------------------------------------------------------------
# Connection and safe arithmetic
# ---------------------------------------------------------------------------


def _connect() -> sqlite3.Connection:
    """Open the compact app database."""
    if not APP_DATA_PATH.exists():
        raise FileNotFoundError(
            f"{APP_DATA_PATH} not found. Run python -m src.build_app_data first."
        )
    return sqlite3.connect(APP_DATA_PATH)


def _query(sql: str, params: Sequence[object] = ()) -> pd.DataFrame:
    """Run a parameterised query and return a DataFrame."""
    connection = _connect()
    try:
        return pd.read_sql_query(sql, connection, params=list(params))
    finally:
        connection.close()


def safe_divide(
    numerator: float | int | None,
    denominator: float | int | None,
    scale: float = 1.0,
) -> float | None:
    """Divide safely, returning None when the denominator is zero or missing."""
    if numerator is None or denominator is None:
        return None
    if pd.isna(numerator) or pd.isna(denominator) or denominator == 0:
        return None
    return float(numerator) / float(denominator) * scale


def strike_rate(runs: float | int | None, balls_faced: float | int | None) -> float | None:
    """Batting strike rate: runs per 100 balls faced."""
    return safe_divide(runs, balls_faced, scale=100.0)


def batting_average(runs: float | int | None, dismissals: float | int | None) -> float | None:
    """Batting average: runs per dismissal."""
    return safe_divide(runs, dismissals)


def economy(runs_conceded: float | int | None, legal_balls: float | int | None) -> float | None:
    """Bowling economy: runs conceded per six legal balls."""
    return safe_divide(runs_conceded, legal_balls, scale=6.0)


def bowling_average(
    runs_conceded: float | int | None, wickets: float | int | None
) -> float | None:
    """Bowling average: runs conceded per wicket."""
    return safe_divide(runs_conceded, wickets)


def bowling_strike_rate(
    legal_balls: float | int | None, wickets: float | int | None
) -> float | None:
    """Bowling strike rate: legal balls per wicket."""
    return safe_divide(legal_balls, wickets)


def percentage(part: float | int | None, whole: float | int | None) -> float | None:
    """Percentage share, safe for zero totals."""
    return safe_divide(part, whole, scale=100.0)


# ---------------------------------------------------------------------------
# Lookup helpers
# ---------------------------------------------------------------------------


def _resolve_id(table: str, id_column: str, name_column: str, name: str, label: str) -> int:
    """Return the integer ID for a name, or raise a helpful error."""
    frame = _query(
        f"SELECT {id_column} AS id FROM {table} "
        f"WHERE {name_column} COLLATE NOCASE = ?",
        (name,),
    )
    if frame.empty:
        raise ValueError(f"Unknown {label}: {name!r}")
    return int(frame["id"].iloc[0])


def _resolve_player(name: str) -> int:
    return _resolve_id("players", "player_id", "player_name", name, "player")


def _resolve_team(name: str) -> int:
    return _resolve_id("teams", "team_id", "team_name", name, "team")


def _resolve_venue(name: str) -> int:
    return _resolve_id("venues", "venue_id", "venue", name, "venue")


def _filter_sql(
    filters: Mapping[str, object] | None,
    player_key: str,
) -> tuple[str, list[object]]:
    """Build an AND-filter clause for batter/bowler summaries."""
    if not filters:
        return "", []

    allowed = {
        player_key,
        "team",
        "season",
        "season_start",
        "season_end",
        "venue",
    }
    unknown = set(filters) - allowed
    if unknown:
        raise ValueError(
            f"Unsupported filter(s): {sorted(unknown)}. Allowed: {sorted(allowed)}"
        )

    clauses: list[str] = []
    params: list[object] = []
    if player_key in filters:
        _resolve_player(str(filters[player_key]))
        clauses.append("p.player_name COLLATE NOCASE = ?")
        params.append(filters[player_key])
    if "team" in filters:
        clauses.append("bt.team_name = ?")
        params.append(filters["team"])
    if "season" in filters:
        clauses.append("m.season_year = ?")
        params.append(filters["season"])
    if "season_start" in filters:
        clauses.append("m.season_year >= ?")
        params.append(filters["season_start"])
    if "season_end" in filters:
        clauses.append("m.season_year <= ?")
        params.append(filters["season_end"])
    if "venue" in filters:
        clauses.append("v.venue = ?")
        params.append(filters["venue"])

    return " AND " + " AND ".join(clauses), params


# ---------------------------------------------------------------------------
# Metadata and filter options
# ---------------------------------------------------------------------------


def seasons() -> pd.DataFrame:
    """Return every season with its match count."""
    return _query(
        """
        SELECT season_year, COUNT(*) AS matches
        FROM matches
        GROUP BY season_year
        ORDER BY season_year
        """
    )


def teams() -> pd.DataFrame:
    """Return every franchise in the database."""
    return _query("SELECT team_id, team_name AS team FROM teams ORDER BY team_name")


def venues() -> pd.DataFrame:
    """Return every venue with its city and match count."""
    return _query(
        """
        SELECT v.venue, v.city, COUNT(m.match_id) AS matches
        FROM venues v
        LEFT JOIN matches m ON m.venue_id = v.venue_id
        GROUP BY v.venue_id, v.venue, v.city
        ORDER BY matches DESC, v.venue
        """
    )


def player_directory() -> pd.DataFrame:
    """Return every player with display name and career matches, for search.

    The short Cricsheet name stays the internal key. ``display_name`` is the
    full name when the build-time profile table has one, otherwise the short
    name. Older databases without the profile table still work.
    """
    try:
        return _query(
            """
            SELECT
                p.player_name AS player,
                COALESCE(NULLIF(pp.display_name, ''), p.player_name) AS display_name,
                c.matches
            FROM players p
            LEFT JOIN player_profiles pp ON pp.player_key = p.player_name
            LEFT JOIN agg_player_career c ON c.player_id = p.player_id
            ORDER BY display_name COLLATE NOCASE
            """
        )
    except sqlite3.OperationalError:
        return _query(
            """
            SELECT p.player_name AS player, p.player_name AS display_name, c.matches
            FROM players p
            LEFT JOIN agg_player_career c ON c.player_id = p.player_id
            ORDER BY p.player_name
            """
        )


def player_profiles() -> pd.DataFrame:
    """Return the display-name and photo table, or an empty frame if absent."""
    columns = [
        "player_key",
        "display_name",
        "short_name",
        "image_url",
        "image_credit_url",
        "image_license",
        "source",
    ]
    try:
        return _query(f"SELECT {', '.join(columns)} FROM player_profiles")
    except sqlite3.OperationalError:
        return pd.DataFrame(columns=columns)


def player_current_team(player: str) -> str:
    """Return the team a player appeared for most recently, or an empty string.

    A player is linked to a team through the deliveries they faced or bowled,
    so this also works for players who only batted or only bowled.
    """
    player_id = _resolve_player(player)
    frame = _query(
        """
        WITH appearances AS (
            SELECT d.batting_team_id AS team_id, m.date
            FROM deliveries d
            JOIN matches m ON m.match_id = d.match_id
            WHERE d.batter_id = ?
            UNION ALL
            SELECT d.bowling_team_id AS team_id, m.date
            FROM deliveries d
            JOIN matches m ON m.match_id = d.match_id
            WHERE d.bowler_id = ?
        )
        SELECT t.team_name
        FROM appearances a
        JOIN teams t ON t.team_id = a.team_id
        ORDER BY a.date DESC
        LIMIT 1
        """,
        (player_id, player_id),
    )
    if frame.empty:
        return ""
    return str(frame["team_name"].iloc[0])


def data_freshness() -> dict[str, object]:
    """Return database coverage and the file modification time."""
    summary = _query(
        """
        SELECT
            MIN(date) AS first_match,
            MAX(date) AS last_match,
            MAX(season_year) AS latest_season,
            COUNT(*) AS matches
        FROM matches
        """
    )
    deliveries = _query("SELECT COUNT(*) AS deliveries FROM deliveries")
    row = summary.iloc[0]
    modified = pd.Timestamp.fromtimestamp(APP_DATA_PATH.stat().st_mtime)
    return {
        "first_match": row["first_match"],
        "last_match": row["last_match"],
        "latest_season": int(row["latest_season"]),
        "matches": int(row["matches"]),
        "deliveries": int(deliveries.iloc[0]["deliveries"]),
        "database_modified": modified,
    }


# ---------------------------------------------------------------------------
# Team and match metrics
# ---------------------------------------------------------------------------


def team_summary(
    season: int | None = None,
    min_matches: int = 0,
    season_start: int | None = None,
    season_end: int | None = None,
) -> pd.DataFrame:
    """Win/loss record for every franchise, optionally for one season or a range.

    Win percentage excludes no-result matches from the denominator. Tied
    matches decided by a super over count as normal wins and losses.
    """
    sql = """
    WITH team_matches AS (
        SELECT match_id, season_year, team1_id AS team_id, winner_id, result_type
        FROM matches
        UNION ALL
        SELECT match_id, season_year, team2_id AS team_id, winner_id, result_type
        FROM matches
    )
    SELECT
        t.team_name AS team,
        COUNT(*) AS scheduled_matches,
        SUM(CASE WHEN tm.result_type <> 'no_result' THEN 1 ELSE 0 END) AS decided_matches,
        SUM(CASE WHEN tm.winner_id = tm.team_id THEN 1 ELSE 0 END) AS wins,
        SUM(
            CASE
                WHEN tm.result_type <> 'no_result' AND tm.winner_id <> tm.team_id
                THEN 1 ELSE 0
            END
        ) AS losses,
        SUM(CASE WHEN tm.result_type = 'no_result' THEN 1 ELSE 0 END) AS no_results,
        SUM(CASE WHEN tm.result_type = 'tie_so' THEN 1 ELSE 0 END) AS super_over_matches,
        ROUND(
            100.0 * SUM(CASE WHEN tm.winner_id = tm.team_id THEN 1 ELSE 0 END)
            / NULLIF(SUM(CASE WHEN tm.result_type <> 'no_result' THEN 1 ELSE 0 END), 0),
            2
        ) AS win_pct
    FROM team_matches tm
    JOIN teams t ON t.team_id = tm.team_id
    WHERE (? IS NULL OR tm.season_year = ?)
      AND (? IS NULL OR tm.season_year >= ?)
      AND (? IS NULL OR tm.season_year <= ?)
    GROUP BY t.team_id, t.team_name
    HAVING decided_matches >= ?
    ORDER BY win_pct DESC, wins DESC
    """
    return _query(
        sql,
        (
            season,
            season,
            season_start,
            season_start,
            season_end,
            season_end,
            min_matches,
        ),
    )


def toss_impact(
    season: int | None = None,
    season_start: int | None = None,
    season_end: int | None = None,
) -> pd.DataFrame:
    """How often the toss winner also wins, split by bat/field decision."""
    sql = """
    SELECT
        toss_decision,
        COUNT(*) AS decided_matches,
        SUM(CASE WHEN winner_id = toss_winner_id THEN 1 ELSE 0 END) AS toss_winner_wins,
        ROUND(
            100.0 * SUM(CASE WHEN winner_id = toss_winner_id THEN 1 ELSE 0 END)
            / NULLIF(COUNT(*), 0),
            2
        ) AS toss_winner_win_pct
    FROM matches
    WHERE result_type <> 'no_result'
      AND (? IS NULL OR season_year = ?)
      AND (? IS NULL OR season_year >= ?)
      AND (? IS NULL OR season_year <= ?)
    GROUP BY toss_decision
    ORDER BY toss_winner_win_pct DESC
    """
    return _query(
        sql,
        (season, season, season_start, season_start, season_end, season_end),
    )


def home_away_summary(
    team: str,
    season_start: int | None = None,
    season_end: int | None = None,
) -> pd.DataFrame:
    """Win percentage at home grounds versus away or neutral venues.

    Home grounds come from ``config.IPL_HOME_CITIES``. The split is a simple
    city match, so it is documented as an approximation rather than an official
    home-fixture list.
    """
    team_id = _resolve_team(team)
    home_cities = IPL_HOME_CITIES.get(team, ())
    city_clause = "0"
    city_params: list[object] = []
    if home_cities:
        city_clause = "m.city IN (" + ",".join("?" for _ in home_cities) + ")"
        city_params = list(home_cities)

    sql = f"""
    WITH team_matches AS (
        SELECT
            m.match_id,
            m.winner_id,
            CASE WHEN {city_clause} THEN 1 ELSE 0 END AS is_home
        FROM matches m
        WHERE (m.team1_id = ? OR m.team2_id = ?)
          AND m.result_type <> 'no_result'
          AND (? IS NULL OR m.season_year >= ?)
          AND (? IS NULL OR m.season_year <= ?)
    )
    SELECT
        CASE WHEN is_home = 1 THEN 'Home' ELSE 'Away / neutral' END AS split,
        COUNT(*) AS decided_matches,
        SUM(CASE WHEN winner_id = ? THEN 1 ELSE 0 END) AS wins,
        ROUND(
            100.0 * SUM(CASE WHEN winner_id = ? THEN 1 ELSE 0 END)
            / NULLIF(COUNT(*), 0),
            2
        ) AS win_pct
    FROM team_matches
    GROUP BY split
    ORDER BY split DESC
    """
    params = [
        *city_params,
        team_id,
        team_id,
        season_start,
        season_start,
        season_end,
        season_end,
        team_id,
        team_id,
    ]
    return _query(sql, params)


def venue_summary(venue: str | None = None, min_matches: int = 0) -> pd.DataFrame:
    """Scoring and chase statistics for each ground."""
    sql = """
    WITH innings_scores AS (
        SELECT
            d.match_id,
            m.venue_id,
            d.innings,
            SUM(d.total_runs) AS score
        FROM deliveries d
        JOIN matches m ON m.match_id = d.match_id
        WHERE d.innings IN (1, 2)
        GROUP BY d.match_id, m.venue_id, d.innings
    ),
    venue_stats AS (
        SELECT
            venue_id,
            COUNT(DISTINCT CASE WHEN innings = 1 THEN match_id END) AS matches,
            AVG(CASE WHEN innings = 1 THEN score END) AS avg_first_innings,
            AVG(CASE WHEN innings = 2 THEN score END) AS avg_second_innings,
            MIN(CASE WHEN innings = 1 THEN score END) AS lowest_first_innings,
            MAX(CASE WHEN innings = 1 THEN score END) AS highest_first_innings
        FROM innings_scores
        GROUP BY venue_id
    ),
    chases AS (
        SELECT
            d.match_id,
            m.venue_id,
            d.batting_team_id,
            m.winner_id
        FROM deliveries d
        JOIN matches m ON m.match_id = d.match_id
        WHERE d.innings = 2
          AND m.result_type <> 'no_result'
        GROUP BY d.match_id, m.venue_id, d.batting_team_id, m.winner_id
    ),
    chase_stats AS (
        SELECT
            venue_id,
            COUNT(*) AS chases,
            SUM(CASE WHEN winner_id = batting_team_id THEN 1 ELSE 0 END) AS chase_wins
        FROM chases
        GROUP BY venue_id
    )
    SELECT
        v.venue,
        v.city,
        vs.matches,
        ROUND(vs.avg_first_innings, 1) AS avg_first_innings,
        ROUND(vs.avg_second_innings, 1) AS avg_second_innings,
        vs.lowest_first_innings,
        vs.highest_first_innings,
        cs.chases,
        ROUND(100.0 * cs.chase_wins / NULLIF(cs.chases, 0), 2) AS chase_win_pct
    FROM venues v
    JOIN venue_stats vs ON vs.venue_id = v.venue_id
    LEFT JOIN chase_stats cs ON cs.venue_id = v.venue_id
    WHERE (? IS NULL OR v.venue = ?)
      AND vs.matches >= ?
    ORDER BY vs.avg_first_innings DESC
    """
    return _query(sql, (venue, venue, min_matches))


def venue_toss_impact(venue: str) -> pd.DataFrame:
    """Toss-decision win rates at one venue."""
    venue_id = _resolve_venue(venue)
    return _query(
        """
        SELECT
            toss_decision,
            COUNT(*) AS decided_matches,
            SUM(CASE WHEN winner_id = toss_winner_id THEN 1 ELSE 0 END) AS toss_winner_wins,
            ROUND(
                100.0 * SUM(CASE WHEN winner_id = toss_winner_id THEN 1 ELSE 0 END)
                / NULLIF(COUNT(*), 0),
                2
            ) AS toss_winner_win_pct
        FROM matches
        WHERE venue_id = ? AND result_type <> 'no_result'
        GROUP BY toss_decision
        ORDER BY decided_matches DESC
        """,
        (venue_id,),
    )


def hyderabad_summary() -> pd.DataFrame:
    """Key numbers for the Rajiv Gandhi International Stadium and SRH there."""
    venue = venue_summary("Rajiv Gandhi International Stadium")
    srh = _query(
        """
        SELECT
            COUNT(*) AS srh_matches,
            SUM(CASE WHEN m.winner_id = srh.team_id THEN 1 ELSE 0 END) AS srh_wins,
            ROUND(
                100.0 * SUM(CASE WHEN m.winner_id = srh.team_id THEN 1 ELSE 0 END)
                / NULLIF(COUNT(*), 0),
                2
            ) AS srh_win_pct
        FROM matches m
        JOIN teams srh ON srh.team_name = 'Sunrisers Hyderabad'
        JOIN venues v ON v.venue_id = m.venue_id
        WHERE v.venue = 'Rajiv Gandhi International Stadium'
          AND m.result_type <> 'no_result'
          AND (m.team1_id = srh.team_id OR m.team2_id = srh.team_id)
        """
    )
    if venue.empty:
        return venue
    for column in srh.columns:
        venue[column] = srh[column].iloc[0]
    return venue


def season_trend(team: str | None = None) -> pd.DataFrame:
    """Season-by-season scoring rate, boundaries, and wickets.

    Pass a team name to restrict the trend to matches that team played.
    """
    team_id = _resolve_team(team) if team else None
    sql = """
    WITH season_stats AS (
        SELECT
            m.season_year,
            COUNT(DISTINCT m.match_id) AS matches,
            SUM(d.total_runs) AS runs,
            SUM(d.is_legal_ball) AS legal_balls,
            SUM(d.is_boundary) AS boundaries,
            SUM(CASE WHEN d.is_boundary = 1 AND d.runs_off_bat = 6 THEN 1 ELSE 0 END) AS sixes,
            SUM(d.is_wicket) AS wickets
        FROM matches m
        JOIN deliveries d ON d.match_id = m.match_id
        WHERE (? IS NULL OR ? IN (m.team1_id, m.team2_id))
        GROUP BY m.season_year
    )
    SELECT
        season_year,
        matches,
        runs,
        ROUND(runs * 6.0 / NULLIF(legal_balls, 0), 2) AS run_rate,
        ROUND(1.0 * runs / NULLIF(matches, 0), 1) AS runs_per_match,
        boundaries,
        sixes,
        wickets,
        ROUND(100.0 * boundaries / NULLIF(legal_balls, 0), 2) AS boundary_pct
    FROM season_stats
    ORDER BY season_year
    """
    return _query(sql, (team_id, team_id))


# ---------------------------------------------------------------------------
# Player summaries
# ---------------------------------------------------------------------------


def batter_summary(
    filters: Mapping[str, object] | None = None,
    min_balls: int = 0,
) -> pd.DataFrame:
    """Career or filtered batting totals for every batter.

    Supported filters: `batter`, `team`, `season`, `venue`.
    `min_balls` removes small samples from rankings.
    """
    filter_sql, params = _filter_sql(filters, "batter")
    sql = f"""
    WITH batter_stats AS (
        SELECT
            p.player_name AS batter,
            COUNT(DISTINCT d.match_id) AS matches,
            COUNT(DISTINCT d.match_id * 10 + d.innings) AS innings,
            SUM(d.runs_off_bat) AS runs,
            SUM(CASE WHEN d.is_wide = 0 THEN 1 ELSE 0 END) AS balls_faced,
            SUM(CASE WHEN d.is_wide = 0 AND d.runs_off_bat = 0 THEN 1 ELSE 0 END) AS dot_balls,
            SUM(CASE WHEN d.is_boundary = 1 THEN 1 ELSE 0 END) AS boundaries,
            SUM(CASE WHEN d.is_boundary = 1 THEN d.runs_off_bat ELSE 0 END) AS boundary_runs,
            SUM(CASE WHEN d.is_wide = 0 AND d.runs_off_bat = 6 THEN 1 ELSE 0 END) AS sixes,
            SUM(
                CASE
                    WHEN d.is_wicket = 1 AND d.dismissed_player_id = d.batter_id
                    THEN 1 ELSE 0
                END
            ) AS dismissals
        FROM deliveries d
        JOIN players p ON p.player_id = d.batter_id
        JOIN teams bt ON bt.team_id = d.batting_team_id
        JOIN matches m ON m.match_id = d.match_id
        JOIN venues v ON v.venue_id = m.venue_id
        WHERE 1 = 1 {filter_sql}
        GROUP BY p.player_id, p.player_name
    )
    SELECT
        batter,
        matches,
        innings,
        runs,
        balls_faced,
        dismissals,
        sixes,
        boundaries,
        boundary_runs,
        ROUND(100.0 * runs / NULLIF(balls_faced, 0), 2) AS strike_rate,
        ROUND(1.0 * runs / NULLIF(dismissals, 0), 2) AS batting_average,
        ROUND(100.0 * boundary_runs / NULLIF(runs, 0), 2) AS boundary_pct,
        ROUND(100.0 * boundaries / NULLIF(balls_faced, 0), 2) AS boundary_ball_pct,
        ROUND(100.0 * dot_balls / NULLIF(balls_faced, 0), 2) AS dot_ball_pct
    FROM batter_stats
    WHERE balls_faced >= ?
    ORDER BY runs DESC
    """
    return _query(sql, (*params, min_balls))


def bowler_summary(
    filters: Mapping[str, object] | None = None,
    min_balls: int = 0,
) -> pd.DataFrame:
    """Career or filtered bowling totals for every bowler.

    Supported filters: `bowler`, `team`, `season`, `venue`.
    `min_balls` is measured in legal balls (six per over).
    """
    filter_sql, params = _filter_sql(filters, "bowler")
    sql = f"""
    WITH bowler_stats AS (
        SELECT
            p.player_name AS bowler,
            COUNT(DISTINCT d.match_id) AS matches,
            COUNT(DISTINCT d.match_id * 10 + d.innings) AS innings,
            SUM(d.is_legal_ball) AS legal_balls,
            SUM(d.bowler_runs) AS runs_conceded,
            SUM(
                CASE
                    WHEN d.is_wicket = 1
                     AND wt.wicket_type NOT IN {NON_BOWLER_DISMISSALS}
                    THEN 1 ELSE 0
                END
            ) AS wickets,
            SUM(d.is_dot_ball) AS dot_balls,
            SUM(CASE WHEN d.is_boundary = 1 THEN 1 ELSE 0 END) AS boundaries_conceded,
            SUM(CASE WHEN d.is_wide = 0 AND d.runs_off_bat = 6 THEN 1 ELSE 0 END) AS sixes_conceded
        FROM deliveries d
        JOIN players p ON p.player_id = d.bowler_id
        JOIN teams bt ON bt.team_id = d.bowling_team_id
        JOIN matches m ON m.match_id = d.match_id
        JOIN venues v ON v.venue_id = m.venue_id
        LEFT JOIN wicket_types wt ON wt.wicket_type_id = d.wicket_type_id
        WHERE 1 = 1 {filter_sql}
        GROUP BY p.player_id, p.player_name
    )
    SELECT
        bowler,
        matches,
        innings,
        legal_balls,
        runs_conceded,
        wickets,
        dot_balls,
        boundaries_conceded,
        sixes_conceded,
        ROUND(runs_conceded * 6.0 / NULLIF(legal_balls, 0), 2) AS economy,
        ROUND(1.0 * runs_conceded / NULLIF(wickets, 0), 2) AS bowling_average,
        ROUND(1.0 * legal_balls / NULLIF(wickets, 0), 2) AS bowling_strike_rate,
        ROUND(100.0 * dot_balls / NULLIF(legal_balls, 0), 2) AS dot_ball_pct
    FROM bowler_stats
    WHERE legal_balls >= ?
    ORDER BY wickets DESC
    """
    return _query(sql, (*params, min_balls))


def phase_stats(
    player: str,
    role: str = "batter",
    season_start: int | None = None,
    season_end: int | None = None,
) -> pd.DataFrame:
    """Batting or bowling statistics split into the three match phases.

    Powerplay = overs 1-6, middle = 7-15, death = 16-20. Super-over deliveries
    are included and fall into the powerplay phase. Optional season bounds let
    the app apply its sidebar range without duplicating the phase SQL.
    """
    if role not in {"batter", "bowler"}:
        raise ValueError("role must be 'batter' or 'bowler'")

    _resolve_player(player)

    range_clause = """
        AND (? IS NULL OR m.season_year >= ?)
        AND (? IS NULL OR m.season_year <= ?)
    """

    if role == "batter":
        sql = f"""
        WITH phases(phase, phase_order) AS (
            VALUES ('powerplay', 1), ('middle', 2), ('death', 3)
        ),
        stats AS (
            SELECT
                CASE
                    WHEN d.over_number <= 6 THEN 'powerplay'
                    WHEN d.over_number <= 15 THEN 'middle'
                    ELSE 'death'
                END AS phase,
                SUM(d.runs_off_bat) AS runs,
                SUM(CASE WHEN d.is_wide = 0 THEN 1 ELSE 0 END) AS balls_faced,
                SUM(CASE WHEN d.is_wide = 0 AND d.runs_off_bat = 0 THEN 1 ELSE 0 END) AS dot_balls,
                SUM(CASE WHEN d.is_boundary = 1 THEN 1 ELSE 0 END) AS boundaries,
                SUM(CASE WHEN d.is_boundary = 1 THEN d.runs_off_bat ELSE 0 END) AS boundary_runs
            FROM deliveries d
            JOIN players p ON p.player_id = d.batter_id
            JOIN matches m ON m.match_id = d.match_id
            WHERE p.player_name COLLATE NOCASE = ?
            {range_clause}
            GROUP BY phase
        )
        SELECT
            ph.phase,
            COALESCE(s.runs, 0) AS runs,
            COALESCE(s.balls_faced, 0) AS balls_faced,
            COALESCE(s.dot_balls, 0) AS dot_balls,
            COALESCE(s.boundaries, 0) AS boundaries,
            ROUND(100.0 * COALESCE(s.runs, 0) / NULLIF(s.balls_faced, 0), 2) AS strike_rate,
            ROUND(
                100.0 * COALESCE(s.boundary_runs, 0) / NULLIF(s.runs, 0), 2
            ) AS boundary_pct,
            ROUND(100.0 * COALESCE(s.dot_balls, 0) / NULLIF(s.balls_faced, 0), 2) AS dot_ball_pct
        FROM phases ph
        LEFT JOIN stats s ON s.phase = ph.phase
        ORDER BY ph.phase_order
        """
    else:
        sql = f"""
        WITH phases(phase, phase_order) AS (
            VALUES ('powerplay', 1), ('middle', 2), ('death', 3)
        ),
        stats AS (
            SELECT
                CASE
                    WHEN d.over_number <= 6 THEN 'powerplay'
                    WHEN d.over_number <= 15 THEN 'middle'
                    ELSE 'death'
                END AS phase,
                SUM(d.is_legal_ball) AS legal_balls,
                SUM(d.bowler_runs) AS runs_conceded,
                SUM(
                    CASE
                        WHEN d.is_wicket = 1
                         AND wt.wicket_type NOT IN {NON_BOWLER_DISMISSALS}
                        THEN 1 ELSE 0
                    END
                ) AS wickets,
                SUM(d.is_dot_ball) AS dot_balls
            FROM deliveries d
            JOIN players p ON p.player_id = d.bowler_id
            JOIN matches m ON m.match_id = d.match_id
            LEFT JOIN wicket_types wt ON wt.wicket_type_id = d.wicket_type_id
            WHERE p.player_name COLLATE NOCASE = ?
            {range_clause}
            GROUP BY phase
        )
        SELECT
            ph.phase,
            COALESCE(s.legal_balls, 0) AS legal_balls,
            COALESCE(s.runs_conceded, 0) AS runs_conceded,
            COALESCE(s.wickets, 0) AS wickets,
            COALESCE(s.dot_balls, 0) AS dot_balls,
            ROUND(6.0 * COALESCE(s.runs_conceded, 0) / NULLIF(s.legal_balls, 0), 2) AS economy,
            ROUND(100.0 * COALESCE(s.dot_balls, 0) / NULLIF(s.legal_balls, 0), 2) AS dot_ball_pct,
            ROUND(1.0 * COALESCE(s.legal_balls, 0) / NULLIF(s.wickets, 0), 2) AS bowling_strike_rate
        FROM phases ph
        LEFT JOIN stats s ON s.phase = ph.phase
        ORDER BY ph.phase_order
        """
    return _query(
        sql, (player, season_start, season_start, season_end, season_end)
    )


def player_compare(p1: str, p2: str) -> pd.DataFrame:
    """Compare two players' batting and bowling records side by side.

    Returns one row per player per role, with `NaN` where a role does not
    apply. This long shape is easy to plot with Plotly.
    """
    columns = [
        "player",
        "role",
        "matches",
        "runs",
        "balls_faced",
        "strike_rate",
        "batting_average",
        "boundary_pct",
        "legal_balls",
        "runs_conceded",
        "wickets",
        "economy",
        "bowling_average",
        "bowling_strike_rate",
        "dot_ball_pct",
    ]
    rows: list[dict[str, object]] = []

    for name in (p1, p2):
        batting = batter_summary({"batter": name})
        if not batting.empty:
            row = batting.iloc[0]
            rows.append(
                {
                    "player": name,
                    "role": "batter",
                    "matches": row["matches"],
                    "runs": row["runs"],
                    "balls_faced": row["balls_faced"],
                    "strike_rate": row["strike_rate"],
                    "batting_average": row["batting_average"],
                    "boundary_pct": row["boundary_pct"],
                    "dot_ball_pct": row["dot_ball_pct"],
                }
            )

        bowling = bowler_summary({"bowler": name})
        if not bowling.empty:
            row = bowling.iloc[0]
            rows.append(
                {
                    "player": name,
                    "role": "bowler",
                    "matches": row["matches"],
                    "legal_balls": row["legal_balls"],
                    "runs_conceded": row["runs_conceded"],
                    "wickets": row["wickets"],
                    "economy": row["economy"],
                    "bowling_average": row["bowling_average"],
                    "bowling_strike_rate": row["bowling_strike_rate"],
                    "dot_ball_pct": row["dot_ball_pct"],
                }
            )

    return pd.DataFrame(rows, columns=columns)


def player_season_summary(player: str) -> pd.DataFrame:
    """Return one player's batting and bowling totals for every season."""
    _resolve_player(player)
    frame = _query(
        """
        SELECT
            s.season_year,
            SUM(s.matches) AS matches,
            SUM(s.innings_batted) AS innings_batted,
            SUM(s.runs) AS runs,
            SUM(s.balls_faced) AS balls_faced,
            SUM(s.dismissals) AS dismissals,
            SUM(s.boundaries) AS boundaries,
            SUM(s.sixes) AS sixes,
            SUM(s.legal_balls) AS legal_balls,
            SUM(s.runs_conceded) AS runs_conceded,
            SUM(s.wickets) AS wickets
        FROM agg_player_season s
        JOIN players p ON p.player_id = s.player_id
        WHERE p.player_name = ? COLLATE NOCASE
        GROUP BY s.season_year
        ORDER BY s.season_year
        """,
        (player,),
    )
    if frame.empty:
        return frame
    frame["strike_rate"] = [
        strike_rate(runs, balls)
        for runs, balls in zip(frame["runs"], frame["balls_faced"])
    ]
    frame["batting_average"] = [
        batting_average(runs, dismissals)
        for runs, dismissals in zip(frame["runs"], frame["dismissals"])
    ]
    frame["economy"] = [
        economy(runs, balls)
        for runs, balls in zip(frame["runs_conceded"], frame["legal_balls"])
    ]
    frame["bowling_average"] = [
        bowling_average(runs, wickets)
        for runs, wickets in zip(frame["runs_conceded"], frame["wickets"])
    ]
    return frame


def team_phase_stats(
    team: str,
    season_start: int | None = None,
    season_end: int | None = None,
) -> pd.DataFrame:
    """Return a team's batting and bowling totals in each match phase."""
    team_id = _resolve_team(team)
    sql = f"""
    WITH phases(phase, phase_order) AS (
        VALUES ('powerplay', 1), ('middle', 2), ('death', 3)
    ),
    batting AS (
        SELECT
            CASE
                WHEN d.over_number <= 6 THEN 'powerplay'
                WHEN d.over_number <= 15 THEN 'middle'
                ELSE 'death'
            END AS phase,
            SUM(d.runs_off_bat) AS runs,
            SUM(CASE WHEN d.is_wide = 0 THEN 1 ELSE 0 END) AS balls_faced,
            SUM(CASE WHEN d.is_boundary = 1 THEN 1 ELSE 0 END) AS boundaries
        FROM deliveries d
        JOIN matches m ON m.match_id = d.match_id
        WHERE d.batting_team_id = ?
          AND (? IS NULL OR m.season_year >= ?)
          AND (? IS NULL OR m.season_year <= ?)
        GROUP BY phase
    ),
    bowling AS (
        SELECT
            CASE
                WHEN d.over_number <= 6 THEN 'powerplay'
                WHEN d.over_number <= 15 THEN 'middle'
                ELSE 'death'
            END AS phase,
            SUM(d.is_legal_ball) AS legal_balls,
            SUM(d.bowler_runs) AS runs_conceded,
            SUM(
                CASE
                    WHEN d.is_wicket = 1
                     AND wt.wicket_type NOT IN {NON_BOWLER_DISMISSALS}
                    THEN 1 ELSE 0
                END
            ) AS wickets
        FROM deliveries d
        JOIN matches m ON m.match_id = d.match_id
        LEFT JOIN wicket_types wt ON wt.wicket_type_id = d.wicket_type_id
        WHERE d.bowling_team_id = ?
          AND (? IS NULL OR m.season_year >= ?)
          AND (? IS NULL OR m.season_year <= ?)
        GROUP BY phase
    )
    SELECT
        ph.phase,
        COALESCE(b.runs, 0) AS batting_runs,
        COALESCE(b.balls_faced, 0) AS batting_balls,
        ROUND(100.0 * COALESCE(b.runs, 0) / NULLIF(b.balls_faced, 0), 2) AS batting_strike_rate,
        COALESCE(b.boundaries, 0) AS batting_boundaries,
        COALESCE(bo.legal_balls, 0) AS bowling_legal_balls,
        COALESCE(bo.runs_conceded, 0) AS bowling_runs_conceded,
        COALESCE(bo.wickets, 0) AS bowling_wickets,
        ROUND(6.0 * COALESCE(bo.runs_conceded, 0) / NULLIF(bo.legal_balls, 0), 2) AS bowling_economy
    FROM phases ph
    LEFT JOIN batting b ON b.phase = ph.phase
    LEFT JOIN bowling bo ON bo.phase = ph.phase
    ORDER BY ph.phase_order
    """
    params = [
        team_id,
        season_start,
        season_start,
        season_end,
        season_end,
        team_id,
        season_start,
        season_start,
        season_end,
        season_end,
    ]
    return _query(sql, params)


def batter_vs_bowler_breakdown(
    batter: str, bowler: str, by: str = "season"
) -> pd.DataFrame:
    """Return a batter-vs-bowler record split by season or by phase.

    ``by='season'`` groups by season year; ``by='phase'`` groups by powerplay
    (overs 1-6), middle (7-15), and death (16-20). Balls exclude wides, and
    dismissals follow the same bowler-credit rule as `batter_vs_bowler`.
    """
    _resolve_player(batter)
    _resolve_player(bowler)
    if by == "season":
        group = "m.season_year"
        label = "season_year"
        order = group
    elif by == "phase":
        group = (
            "CASE WHEN d.over_number <= 6 THEN 'powerplay' "
            "WHEN d.over_number <= 15 THEN 'middle' ELSE 'death' END"
        )
        label = "phase"
        order = (
            "CASE "
            "WHEN d.over_number <= 6 THEN 1 "
            "WHEN d.over_number <= 15 THEN 2 ELSE 3 END"
        )
    else:
        raise ValueError("by must be 'season' or 'phase'")

    frame = _query(
        f"""
        SELECT
            {group} AS {label},
            COUNT(*) AS deliveries,
            SUM(CASE WHEN d.is_wide = 0 THEN 1 ELSE 0 END) AS balls,
            SUM(d.runs_off_bat) AS runs,
            SUM(CASE WHEN d.is_wide = 0 AND d.runs_off_bat = 0 THEN 1 ELSE 0 END) AS dot_balls,
            SUM(CASE WHEN d.is_boundary = 1 AND d.runs_off_bat = 4 THEN 1 ELSE 0 END) AS fours,
            SUM(CASE WHEN d.is_boundary = 1 AND d.runs_off_bat = 6 THEN 1 ELSE 0 END) AS sixes,
            SUM(
                CASE
                    WHEN d.is_wicket = 1
                     AND d.dismissed_player_id = d.batter_id
                     AND wt.wicket_type NOT IN {NON_BOWLER_DISMISSALS}
                    THEN 1 ELSE 0
                END
            ) AS dismissals
        FROM deliveries d
        JOIN players bat ON bat.player_id = d.batter_id
        JOIN players bowl ON bowl.player_id = d.bowler_id
        JOIN matches m ON m.match_id = d.match_id
        LEFT JOIN wicket_types wt ON wt.wicket_type_id = d.wicket_type_id
        WHERE bat.player_name COLLATE NOCASE = ?
          AND bowl.player_name COLLATE NOCASE = ?
        GROUP BY {group}
        ORDER BY {order}
        """,
        (batter, bowler),
    )
    if frame.empty:
        return pd.DataFrame(
            columns=[
                label,
                "deliveries",
                "balls",
                "runs",
                "dot_balls",
                "fours",
                "sixes",
                "dismissals",
                "strike_rate",
                "dot_ball_pct",
                "batting_average",
            ]
        )
    frame["strike_rate"] = (
        100.0 * frame["runs"] / frame["balls"].where(frame["balls"] > 0)
    ).round(2)
    frame["dot_ball_pct"] = (
        100.0 * frame["dot_balls"] / frame["balls"].where(frame["balls"] > 0)
    ).round(2)
    frame["batting_average"] = (
        frame["runs"] / frame["dismissals"].where(frame["dismissals"] > 0)
    ).round(2)
    return frame



def batter_vs_bowler(batter: str, bowler: str) -> pd.DataFrame:
    """Head-to-head record for one batter against one bowler."""
    _resolve_player(batter)
    _resolve_player(bowler)
    sql = f"""
    SELECT
        bat.player_name AS batter,
        bowl.player_name AS bowler,
        COUNT(*) AS deliveries,
        SUM(CASE WHEN d.is_wide = 0 THEN 1 ELSE 0 END) AS balls,
        SUM(d.runs_off_bat) AS runs,
        SUM(CASE WHEN d.is_boundary = 1 THEN 1 ELSE 0 END) AS boundaries,
        SUM(CASE WHEN d.is_wide = 0 AND d.runs_off_bat = 0 THEN 1 ELSE 0 END) AS dot_balls,
        SUM(
            CASE
                WHEN d.is_wicket = 1
                 AND d.dismissed_player_id = d.batter_id
                 AND wt.wicket_type NOT IN {NON_BOWLER_DISMISSALS}
                THEN 1 ELSE 0
            END
        ) AS dismissals
    FROM deliveries d
    JOIN players bat ON bat.player_id = d.batter_id
    JOIN players bowl ON bowl.player_id = d.bowler_id
    LEFT JOIN wicket_types wt ON wt.wicket_type_id = d.wicket_type_id
    WHERE bat.player_name COLLATE NOCASE = ?
      AND bowl.player_name COLLATE NOCASE = ?
    GROUP BY bat.player_name, bowl.player_name
    """
    frame = _query(sql, (batter, bowler))
    if frame.empty:
        return pd.DataFrame(
            columns=[
                "batter",
                "bowler",
                "deliveries",
                "balls",
                "runs",
                "boundaries",
                "dot_balls",
                "dismissals",
                "strike_rate",
                "dot_ball_pct",
            ]
        )
    frame["strike_rate"] = (
        100.0 * frame["runs"] / frame["balls"].where(frame["balls"] > 0)
    ).round(2)
    frame["dot_ball_pct"] = (
        100.0 * frame["dot_balls"] / frame["balls"].where(frame["balls"] > 0)
    ).round(2)
    return frame


# ---------------------------------------------------------------------------
# Rankings
# ---------------------------------------------------------------------------


def top_n(
    metric: str,
    n: int = 10,
    role: str = "batter",
    min_balls: int = 0,
    season: int | None = None,
) -> pd.DataFrame:
    """Return the top `n` players for a metric.

    Batter metrics: runs, strike_rate, batting_average, boundary_pct, sixes,
    balls_faced.
    Bowler metrics: wickets, economy, bowling_average, bowling_strike_rate,
    dot_ball_pct, legal_balls.
    """
    if n <= 0:
        raise ValueError("n must be greater than zero")

    filters: dict[str, object] = {}
    if season is not None:
        filters["season"] = season

    if role == "batter":
        if metric not in BATTER_METRICS:
            raise ValueError(
                f"Unknown batter metric: {metric!r}. Choose from {sorted(BATTER_METRICS)}"
            )
        frame = batter_summary(filters or None, min_balls=min_balls)
        ascending = BATTER_METRICS[metric]
    elif role == "bowler":
        if metric not in BOWLER_METRICS:
            raise ValueError(
                f"Unknown bowler metric: {metric!r}. Choose from {sorted(BOWLER_METRICS)}"
            )
        frame = bowler_summary(filters or None, min_balls=min_balls)
        ascending = BOWLER_METRICS[metric]
    else:
        raise ValueError("role must be 'batter' or 'bowler'")

    if metric not in frame.columns:
        raise ValueError(f"Metric {metric!r} is not available for role {role!r}")

    ranked = frame.dropna(subset=[metric]).sort_values(metric, ascending=ascending)
    return ranked.head(n).reset_index(drop=True)


__all__ = [
    "BATTER_METRICS",
    "BOWLER_METRICS",
    "PHASES",
    "batting_average",
    "batter_summary",
    "batter_vs_bowler",
    "batter_vs_bowler_breakdown",
    "bowler_summary",
    "bowling_average",
    "bowling_strike_rate",
    "data_freshness",
    "economy",
    "home_away_summary",
    "hyderabad_summary",
    "percentage",
    "phase_stats",
    "player_compare",
    "player_current_team",
    "player_directory",
    "player_profiles",
    "player_season_summary",
    "safe_divide",
    "season_trend",
    "seasons",
    "strike_rate",
    "team_phase_stats",
    "team_summary",
    "teams",
    "top_n",
    "toss_impact",
    "venue_summary",
    "venue_toss_impact",
    "venues",
]
