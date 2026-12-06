"""Match-preview engine built from the compact app database.

The engine turns historical ball-by-ball data into a pre-match preview:
active teams, a data-derived likely XI, per-player context stats, batter-vs-
bowler matchups, and rule-based advantages/disadvantages.

Design rules:
- Every number comes from the database. Nothing is typed in by hand.
- Every rate uses `safe_divide`; small samples are tagged `Limited` or
  `No data` and never produce an advantage or disadvantage.
- Roles are derived from batting and bowling volume only. The data has no
  wicketkeeper or overseas field, so the engine never claims either.
- Preview queries read the precomputed `agg_*` tables, which keeps each call
  well under one second on Streamlit Cloud.

Run the database build first:
    python -m src.build_database
    python -m src.build_app_data
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from src import config
from src.metrics import economy, safe_divide, strike_rate

# Reliability tags.
RELIABLE = "Reliable"
LIMITED = "Limited"
NO_DATA = "No data"

# Sentinel shared with the UI: no single venue selected.
ALL_STADIUMS_LABEL = config.ALL_STADIUMS_LABEL

# The database stores the historical city spelling, so accept the modern name.
CITY_ALIASES = {
    "bengaluru": "Bangalore",
    "bombay": "Mumbai",
    "calcutta": "Kolkata",
    "madras": "Chennai",
}

# Columns returned for every batter-bowler pair, including empty ones.
MATCHUP_COLUMNS = [
    "direction",
    "batter",
    "bowler",
    "deliveries",
    "balls",
    "runs",
    "dismissals",
    "boundaries",
    "sixes",
    "dot_balls",
    "strike_rate",
    "dot_ball_pct",
    "reliability",
]


# ---------------------------------------------------------------------------
# Connection and small helpers
# ---------------------------------------------------------------------------


def _connect() -> sqlite3.Connection:
    """Open the compact app database."""
    if not config.APP_DATA_PATH.exists():
        raise FileNotFoundError(
            f"{config.APP_DATA_PATH} not found. Run python -m src.build_app_data first."
        )
    return sqlite3.connect(config.APP_DATA_PATH)


def _query(sql: str, params: Sequence[object] = ()) -> pd.DataFrame:
    """Run a parameterised query and return a DataFrame."""
    connection = _connect()
    try:
        return pd.read_sql_query(sql, connection, params=list(params))
    finally:
        connection.close()


def _scalar(sql: str, params: Sequence[object] = ()) -> object:
    """Run a query and return the first cell."""
    connection = _connect()
    try:
        row = connection.execute(sql, list(params)).fetchone()
        return None if row is None else row[0]
    finally:
        connection.close()


def _as_int(value: object) -> int:
    """Convert a possibly missing numeric value to an int."""
    if value is None or pd.isna(value):
        return 0
    return int(value)


def _as_float(value: object) -> float | None:
    """Convert a possibly missing numeric value to a float."""
    if value is None or pd.isna(value):
        return None
    return float(value)


def reliability_tag(sample: int, threshold: int) -> str:
    """Tag a sample as Reliable, Limited, or No data."""
    if sample is None or sample <= 0:
        return NO_DATA
    return RELIABLE if sample >= threshold else LIMITED


def _latest_season() -> int:
    """Return the most recent season year in the database."""
    return int(_scalar("SELECT MAX(season_year) FROM matches"))


def _is_all_stadiums(venue: str | None) -> bool:
    """Return True when the UI sentinel means "no single venue"."""
    if not venue:
        return True
    return str(venue).strip().casefold() in {"all stadiums", "all"}


def _resolve_team_id(team: str) -> int | None:
    """Return a team ID, or None when the team has no history."""
    value = _scalar(
        "SELECT team_id FROM teams WHERE team_name = ? COLLATE NOCASE", (team,)
    )
    return None if value is None else int(value)


def _resolve_player_id(player: str) -> int | None:
    """Return a player ID, or None when the player is unknown."""
    value = _scalar(
        "SELECT player_id FROM players WHERE player_name = ? COLLATE NOCASE", (player,)
    )
    return None if value is None else int(value)


def _resolve_venue_id(venue: str) -> int | None:
    """Return a venue ID from an exact venue name or a city name."""
    city = CITY_ALIASES.get(venue.strip().casefold(), venue)
    frame = _query(
        """
        SELECT v.venue_id
        FROM venues v
        LEFT JOIN matches m ON m.venue_id = v.venue_id
        WHERE v.venue = ? COLLATE NOCASE OR v.city = ? COLLATE NOCASE
        GROUP BY v.venue_id
        ORDER BY
            CASE WHEN v.venue = ? COLLATE NOCASE THEN 0 ELSE 1 END,
            COUNT(m.match_id) DESC
        LIMIT 1
        """,
        (venue, city, venue),
    )
    return None if frame.empty else int(frame["venue_id"].iloc[0])


def _venue_name(venue_id: int) -> str | None:
    """Return the canonical venue name for an ID."""
    value = _scalar("SELECT venue FROM venues WHERE venue_id = ?", (venue_id,))
    return None if value is None else str(value)


# ---------------------------------------------------------------------------
# Team and squad discovery
# ---------------------------------------------------------------------------


def active_teams() -> pd.DataFrame:
    """Return teams that played in the latest season, with match counts."""
    season = _latest_season()
    return _query(
        """
        WITH team_matches AS (
            SELECT match_id, season_year, team1_id AS team_id FROM matches
            UNION ALL
            SELECT match_id, season_year, team2_id AS team_id FROM matches
        )
        SELECT
            t.team_id,
            t.team_name AS team,
            COUNT(*) AS matches
        FROM team_matches tm
        JOIN teams t ON t.team_id = tm.team_id
        WHERE tm.season_year = ?
        GROUP BY t.team_id, t.team_name
        ORDER BY t.team_name
        """,
        (season,),
    )


def _team_last_five(team_id: int, season: int) -> list[int]:
    """Return the match IDs of a team's last five matches in a season."""
    frame = _query(
        """
        SELECT match_id
        FROM matches
        WHERE season_year = ?
          AND (team1_id = ? OR team2_id = ?)
        ORDER BY date DESC, match_id DESC
        LIMIT 5
        """,
        (season, team_id, team_id),
    )
    return [int(value) for value in frame["match_id"]]


def _last_five_counts(match_ids: Sequence[int]) -> dict[int, int]:
    """Count appearances per player across the given matches."""
    if not match_ids:
        return {}
    placeholders = ",".join("?" for _ in match_ids)
    frame = _query(
        f"""
        SELECT player_id, COUNT(*) AS last_five_matches
        FROM agg_player_match
        WHERE match_id IN ({placeholders})
        GROUP BY player_id
        """,
        list(match_ids),
    )
    return dict(zip(frame["player_id"], frame["last_five_matches"]))


def _classify_role(
    balls_faced: int,
    legal_balls: int,
    batting_position: float | None,
) -> str:
    """Classify a player as batter, bowler, all-rounder, or unknown.

    Uses career volume and average batting position only. No wicketkeeper or
    overseas information exists in the data.
    """
    position = _as_float(batting_position)
    if (
        balls_faced >= config.ROLE_ALL_ROUNDER_BALLS
        and legal_balls >= config.ROLE_ALL_ROUNDER_BALLS
    ):
        ratio = min(balls_faced, legal_balls) / max(balls_faced, legal_balls)
        if ratio >= config.ROLE_ALL_ROUNDER_RATIO:
            return "all-rounder"
    if legal_balls >= config.ROLE_BOWLER_BALLS and legal_balls >= balls_faced:
        return "bowler"
    if balls_faced >= config.ROLE_BATTER_BALLS and (
        position is None or position <= config.ROLE_TOP_ORDER_POSITION
    ):
        return "batter"
    if legal_balls >= config.ROLE_BOWLER_BALLS:
        return "bowler"
    if balls_faced >= legal_balls:
        return "batter"
    if legal_balls > 0:
        return "bowler"
    return "unknown"


def player_role(player: str) -> str:
    """Return batter, bowler, all-rounder, or unknown from career data."""
    frame = _query(
        """
        SELECT c.balls_faced, c.legal_balls, c.batting_position
        FROM agg_player_career c
        JOIN players p ON p.player_id = c.player_id
        WHERE p.player_name = ? COLLATE NOCASE
        """,
        (player,),
    )
    if frame.empty:
        return "unknown"
    row = frame.iloc[0]
    return _classify_role(
        _as_int(row["balls_faced"]),
        _as_int(row["legal_balls"]),
        _as_float(row["batting_position"]),
    )


def _pool_seasons(season: int) -> list[int]:
    """Return the seasons used to build the automatic squad pool."""
    count = max(1, int(config.PREVIEW_POOL_SEASONS))
    return [season - offset for offset in range(count)]


def _season_weight(season: int, latest_season: int) -> float:
    """Return the ranking weight for one season (latest season is highest)."""
    offset = latest_season - season
    return float(config.PREVIEW_SEASON_WEIGHTS.get(offset, 0.0))


def _auto_pool(team_id: int, season: int) -> pd.DataFrame:
    """Build the automatic squad pool from the configured season window.

    The pool starts with players from the latest season and the season before
    it. Ranking weight is multiplied by ``PREVIEW_SEASON_WEIGHTS`` so recent
    appearances count more, while a player who missed a season can still make
    the squad. Displayed totals are summed across the window.
    """
    seasons = _pool_seasons(season)
    placeholders = ",".join("?" for _ in seasons)
    frame = _query(
        f"""
        SELECT
            s.player_id,
            p.player_name AS player,
            s.team_id,
            s.season_year,
            s.matches,
            s.innings_batted,
            s.innings_bowled,
            s.runs,
            s.balls_faced,
            s.dismissals,
            s.boundaries,
            s.sixes,
            s.legal_balls,
            s.runs_conceded,
            s.wickets,
            s.batting_position,
            c.balls_faced AS career_balls_faced,
            c.legal_balls AS career_legal_balls,
            c.batting_position AS career_batting_position
        FROM agg_player_season s
        JOIN players p ON p.player_id = s.player_id
        JOIN agg_player_career c ON c.player_id = s.player_id
        WHERE s.team_id = ? AND s.season_year IN ({placeholders})
        """,
        [team_id, *seasons],
    )
    if frame.empty:
        return frame

    # Weighted matches feed the XI ranking; the other totals are displayed as
    # a combined last-two-season record.
    frame["season_weight"] = [
        _season_weight(int(value), season) for value in frame["season_year"]
    ]
    frame["weighted_matches"] = frame["matches"] * frame["season_weight"]
    frame["position_weight"] = (
        frame["batting_position"].fillna(0)
        * frame["matches"]
        * frame["season_weight"]
    )
    frame["position_den"] = (
        frame["batting_position"].notna().astype(int)
        * frame["matches"]
        * frame["season_weight"]
    )

    summed = frame.groupby(["player_id", "player"], as_index=False).agg(
        team_id=("team_id", "first"),
        matches=("matches", "sum"),
        innings_batted=("innings_batted", "sum"),
        innings_bowled=("innings_bowled", "sum"),
        runs=("runs", "sum"),
        balls_faced=("balls_faced", "sum"),
        dismissals=("dismissals", "sum"),
        boundaries=("boundaries", "sum"),
        sixes=("sixes", "sum"),
        legal_balls=("legal_balls", "sum"),
        runs_conceded=("runs_conceded", "sum"),
        wickets=("wickets", "sum"),
        weighted_matches=("weighted_matches", "sum"),
        position_weight=("position_weight", "sum"),
        position_den=("position_den", "sum"),
        career_balls_faced=("career_balls_faced", "first"),
        career_legal_balls=("career_legal_balls", "first"),
        career_batting_position=("career_batting_position", "first"),
    )
    summed["batting_position"] = (
        summed["position_weight"]
        / summed["position_den"].where(summed["position_den"] > 0)
    )
    summed = summed.drop(columns=["position_weight", "position_den"])
    summed["season_year"] = season

    last_five = _last_five_counts(_team_last_five(team_id, season))
    summed["last_five_matches"] = (
        summed["player_id"].map(last_five).fillna(0).astype(int)
    )
    summed["role"] = [
        _classify_role(
            _as_int(balls), _as_int(legal), _as_float(position)
        )
        for balls, legal, position in zip(
            summed["career_balls_faced"],
            summed["career_legal_balls"],
            summed["career_batting_position"],
        )
    ]
    return _add_pool_flags(summed)


def _add_pool_flags(frame: pd.DataFrame) -> pd.DataFrame:
    """Add ranking weight and batting/bowling option flags to a pool."""
    pool = frame.copy()
    weight_base = (
        pool["weighted_matches"] if "weighted_matches" in pool.columns else pool["matches"]
    )
    pool["weight"] = weight_base + config.PREVIEW_LAST_FIVE_BONUS * pool[
        "last_five_matches"
    ]
    pool["is_batting_option"] = (
        pool["role"].isin(["batter", "all-rounder"])
        | (pool["balls_faced"] >= config.PREVIEW_BATTER_MIN_BALLS)
    )
    pool["is_bowling_option"] = (
        pool["role"].isin(["bowler", "all-rounder"])
        | (pool["legal_balls"] >= config.PREVIEW_BOWLING_OPTION_MIN_BALLS)
    )
    return pool


def _empty_pool() -> pd.DataFrame:
    """Return an empty pool with the expected columns."""
    return pd.DataFrame(
        columns=[
            "player_id",
            "player",
            "team_id",
            "season_year",
            "matches",
            "innings_batted",
            "innings_bowled",
            "runs",
            "balls_faced",
            "dismissals",
            "boundaries",
            "sixes",
            "legal_balls",
            "runs_conceded",
            "wickets",
            "batting_position",
            "career_balls_faced",
            "career_legal_balls",
            "career_batting_position",
            "last_five_matches",
            "role",
            "weighted_matches",
            "weight",
            "is_batting_option",
            "is_bowling_option",
        ]
    )


def _player_season_row(player_id: int, season: int) -> dict[str, object]:
    """Return one player's season totals (any team) or zeros."""
    season_frame = _query(
        """
        SELECT
            SUM(matches) AS matches,
            SUM(innings_batted) AS innings_batted,
            SUM(innings_bowled) AS innings_bowled,
            SUM(runs) AS runs,
            SUM(balls_faced) AS balls_faced,
            SUM(dismissals) AS dismissals,
            SUM(boundaries) AS boundaries,
            SUM(sixes) AS sixes,
            SUM(legal_balls) AS legal_balls,
            SUM(runs_conceded) AS runs_conceded,
            SUM(wickets) AS wickets,
            AVG(batting_position) AS batting_position
        FROM agg_player_season
        WHERE player_id = ? AND season_year = ?
        """,
        (player_id, season),
    )
    career = _query(
        """
        SELECT balls_faced, legal_balls, batting_position
        FROM agg_player_career WHERE player_id = ?
        """,
        (player_id,),
    )
    row: dict[str, object] = {
        "matches": 0,
        "innings_batted": 0,
        "innings_bowled": 0,
        "runs": 0,
        "balls_faced": 0,
        "dismissals": 0,
        "boundaries": 0,
        "sixes": 0,
        "legal_balls": 0,
        "runs_conceded": 0,
        "wickets": 0,
        "batting_position": None,
        "career_balls_faced": 0,
        "career_legal_balls": 0,
        "career_batting_position": None,
    }
    if not season_frame.empty:
        for column in season_frame.columns:
            row[column] = season_frame.iloc[0][column]
    if not career.empty:
        row["career_balls_faced"] = career.iloc[0]["balls_faced"]
        row["career_legal_balls"] = career.iloc[0]["legal_balls"]
        row["career_batting_position"] = career.iloc[0]["batting_position"]
    return row


def _override_pool(
    team: str, season: int, override_path: Path
) -> tuple[pd.DataFrame | None, str | None]:
    """Load a squad override CSV for one team, if it lists that team."""
    if not override_path.exists():
        return None, None

    try:
        overrides = pd.read_csv(override_path)
    except (OSError, pd.errors.EmptyDataError):
        return None, f"Could not read squad override: {override_path}"

    required = {"team", "player"}
    if not required <= set(overrides.columns):
        return None, (
            "Squad override must have columns `team` and `player`; "
            f"found {sorted(overrides.columns)}"
        )

    selected = overrides[
        overrides["team"].astype(str).str.strip().str.casefold()
        == team.strip().casefold()
    ]
    if selected.empty:
        return None, None

    rows: list[dict[str, object]] = []
    last_five = _last_five_counts(_team_last_five(_resolve_team_id(team) or 0, season))
    for name in selected["player"].astype(str).str.strip().drop_duplicates():
        player_id = _resolve_player_id(name)
        if player_id is None:
            rows.append(
                {
                    "player_id": 0,
                    "player": name,
                    "team_id": _resolve_team_id(team) or 0,
                    "season_year": season,
                    **_player_season_row(0, season),
                    "last_five_matches": 0,
                }
            )
            continue
        row = {
            "player_id": player_id,
            "player": name,
            "team_id": _resolve_team_id(team) or 0,
            "season_year": season,
            **_player_season_row(player_id, season),
            "last_five_matches": last_five.get(player_id, 0),
        }
        rows.append(row)

    pool = pd.DataFrame(rows)
    pool["weighted_matches"] = pool["matches"]
    pool["role"] = [
        _classify_role(
            _as_int(balls), _as_int(legal), _as_float(position)
        )
        for balls, legal, position in zip(
            pool["career_balls_faced"],
            pool["career_legal_balls"],
            pool["career_batting_position"],
        )
    ]
    pool = _add_pool_flags(pool)
    return pool, f"Squad override loaded from {override_path.name}"


def _squad_pool(
    team: str, team_id: int | None, season: int, override_path: Path | None
) -> tuple[pd.DataFrame, str | None, str]:
    """Return the pool to rank, preferring an override when it exists."""
    path = Path(override_path) if override_path is not None else config.SQUAD_OVERRIDE_PATH
    override, message = _override_pool(team, season, path)
    if override is not None and not override.empty:
        return override, message, "override"
    if team_id is None:
        return _empty_pool(), None, "auto"
    return _auto_pool(team_id, season), message, "auto"


def likely_xi(
    team: str,
    n: int = 11,
    override_path: Path | None = None,
) -> dict[str, object]:
    """Pick a likely XI from the latest season, balanced by data.

    Players are ranked by matches played plus extra weight for appearances in
    the team's last five matches. The selection is then repaired until it has
    at least `PREVIEW_MIN_BATTERS` batting options and
    `PREVIEW_MIN_BOWLING_OPTIONS` bowling options.

    Returns a dict with `xi`, `pool`, `message`, and the counts used.
    """
    season = _latest_season()
    team_id = _resolve_team_id(team)
    pool, override_message, source = _squad_pool(team, team_id, season, override_path)

    if pool.empty:
        message = (
            f"No match data for {team!r} in {season}. Add players to "
            f"{config.SQUAD_OVERRIDE_PATH.name} to preview a new franchise."
        )
        return {
            "team": team,
            "season": season,
            "xi": _empty_pool(),
            "pool": _empty_pool(),
            "message": message,
            "batting_options": 0,
            "bowling_options": 0,
            "source": source,
        }

    ranked = pool.sort_values(
        ["weight", "matches", "balls_faced", "legal_balls"],
        ascending=False,
    ).reset_index(drop=True)
    selected = list(ranked.head(n)["player"])
    pool_by_name = ranked.set_index("player")

    def count_flag(flag: str) -> int:
        return int(sum(bool(pool_by_name.loc[name, flag]) for name in selected))

    def repair(flag: str, target: int) -> None:
        """Swap low-weight players until the XI meets a balance target."""
        while count_flag(flag) < target:
            removable = [
                name for name in selected if not pool_by_name.loc[name, flag]
            ]
            additions = [
                name
                for name in ranked["player"]
                if name not in selected and pool_by_name.loc[name, flag]
            ]
            if not removable or not additions:
                break
            out_name = min(removable, key=lambda name: pool_by_name.loc[name, "weight"])
            in_name = max(additions, key=lambda name: pool_by_name.loc[name, "weight"])
            selected[selected.index(out_name)] = in_name

    repair("is_bowling_option", config.PREVIEW_MIN_BOWLING_OPTIONS)
    repair("is_batting_option", config.PREVIEW_MIN_BATTERS)

    xi = pool[pool["player"].isin(selected)].copy()
    xi = xi.sort_values(
        ["batting_position", "weight"],
        ascending=[True, False],
        na_position="last",
    ).reset_index(drop=True)
    xi["batting_order"] = range(1, len(xi) + 1)

    message = override_message
    if len(xi) < n:
        message = (
            f"Only {len(xi)} players available for {team!r}; "
            f"the XI is short of {n}."
        )

    return {
        "team": team,
        "season": season,
        "xi": xi,
        "pool": pool,
        "message": message,
        "batting_options": int(xi["is_batting_option"].sum()),
        "bowling_options": int(xi["is_bowling_option"].sum()),
        "source": source,
    }


# ---------------------------------------------------------------------------
# Context stats
# ---------------------------------------------------------------------------


def _empty_batting() -> dict[str, object]:
    """Return an empty batting block."""
    return {
        "matches": 0,
        "innings": 0,
        "runs": 0,
        "balls_faced": 0,
        "dismissals": 0,
        "boundaries": 0,
        "sixes": 0,
        "dot_balls": 0,
        "strike_rate": None,
        "batting_average": None,
        "boundary_ball_pct": None,
        "dot_ball_pct": None,
        "reliability": NO_DATA,
        "sample_size": 0,
    }


def _empty_bowling() -> dict[str, object]:
    """Return an empty bowling block."""
    return {
        "matches": 0,
        "innings": 0,
        "legal_balls": 0,
        "runs_conceded": 0,
        "wickets": 0,
        "dot_balls": 0,
        "economy": None,
        "bowling_average": None,
        "bowling_strike_rate": None,
        "dot_ball_pct": None,
        "reliability": NO_DATA,
        "sample_size": 0,
    }


def _batting_block(row: pd.Series | dict[str, object], threshold: int) -> dict[str, object]:
    """Build a batting stat block with reliability from a joined row."""
    balls = _as_int(row.get("balls_faced", 0))
    runs = _as_int(row.get("runs", 0))
    dismissals = _as_int(row.get("dismissals", 0))
    boundaries = _as_int(row.get("boundaries", 0))
    dot_balls = _as_int(row.get("dot_balls_bat", row.get("dot_balls", 0)))
    return {
        "matches": _as_int(row.get("matches_bat", row.get("matches", 0))),
        "innings": _as_int(
            row.get("innings_bat", row.get("innings_batted", row.get("innings", 0)))
        ),
        "runs": runs,
        "balls_faced": balls,
        "dismissals": dismissals,
        "boundaries": boundaries,
        "sixes": _as_int(row.get("sixes", 0)),
        "dot_balls": dot_balls,
        "strike_rate": strike_rate(runs, balls),
        "batting_average": safe_divide(runs, dismissals),
        "boundary_ball_pct": safe_divide(boundaries, balls, scale=100.0),
        "dot_ball_pct": safe_divide(dot_balls, balls, scale=100.0),
        "reliability": reliability_tag(balls, threshold),
        "sample_size": balls,
    }


def _bowling_block(row: pd.Series | dict[str, object], threshold: int) -> dict[str, object]:
    """Build a bowling stat block with reliability from a joined row."""
    legal_balls = _as_int(row.get("legal_balls", 0))
    runs_conceded = _as_int(row.get("runs_conceded", 0))
    wickets = _as_int(row.get("wickets", 0))
    dot_balls = _as_int(row.get("dot_balls_bowl", row.get("dot_balls", 0)))
    return {
        "matches": _as_int(row.get("matches_bowl", row.get("matches", 0))),
        "innings": _as_int(
            row.get("innings_bowl", row.get("innings_bowled", row.get("innings", 0)))
        ),
        "legal_balls": legal_balls,
        "runs_conceded": runs_conceded,
        "wickets": wickets,
        "dot_balls": dot_balls,
        "economy": economy(runs_conceded, legal_balls),
        "bowling_average": safe_divide(runs_conceded, wickets),
        "bowling_strike_rate": safe_divide(legal_balls, wickets),
        "dot_ball_pct": safe_divide(dot_balls, legal_balls, scale=100.0),
        "reliability": reliability_tag(legal_balls, threshold),
        "sample_size": legal_balls,
    }


def _context(
    player: str,
    label: str,
    sql: str,
    params: Sequence[object],
    batting_threshold: int,
    bowling_threshold: int,
) -> dict[str, object]:
    """Load one context row and split it into batting and bowling blocks."""
    frame = _query(sql, params)
    if frame.empty:
        return {
            "player": player,
            "context": label,
            "batting": _empty_batting(),
            "bowling": _empty_bowling(),
        }
    row = frame.iloc[0]
    return {
        "player": player,
        "context": label,
        "batting": _batting_block(row, batting_threshold),
        "bowling": _bowling_block(row, bowling_threshold),
    }


def player_at_venue(player: str, venue: str) -> dict[str, object]:
    """Return a player's batting and bowling record at one venue."""
    if _is_all_stadiums(venue):
        return {
            "player": player,
            "context": config.ALL_STADIUMS_LABEL,
            "batting": _empty_batting(),
            "bowling": _empty_bowling(),
            "message": "Venue not selected",
        }
    player_id = _resolve_player_id(player)
    venue_id = _resolve_venue_id(venue)
    if player_id is None or venue_id is None:
        return {
            "player": player,
            "context": venue,
            "batting": _empty_batting(),
            "bowling": _empty_bowling(),
            "message": NO_DATA,
        }
    result = _context(
        player,
        venue,
        "SELECT * FROM agg_player_venue WHERE player_id = ? AND venue_id = ?",
        (player_id, venue_id),
        config.RELIABILITY_BATTER_VENUE_BALLS,
        config.RELIABILITY_BOWLER_BALLS,
    )
    result["message"] = None
    return result


def player_vs_team(player: str, opp_team: str) -> dict[str, object]:
    """Return a player's batting and bowling record against one opponent."""
    player_id = _resolve_player_id(player)
    opp_id = _resolve_team_id(opp_team)
    if player_id is None or opp_id is None:
        return {
            "player": player,
            "context": opp_team,
            "batting": _empty_batting(),
            "bowling": _empty_bowling(),
            "message": NO_DATA,
        }
    result = _context(
        player,
        opp_team,
        "SELECT * FROM agg_player_team WHERE player_id = ? AND opponent_team_id = ?",
        (player_id, opp_id),
        config.RELIABILITY_BATTER_TEAM_BALLS,
        config.RELIABILITY_BOWLER_BALLS,
    )
    result["message"] = None
    return result


def player_form(player: str, last_n_matches: int = 5) -> dict[str, object]:
    """Return a player's per-match stats and totals over recent matches."""
    player_id = _resolve_player_id(player)
    columns = [
        "match_id",
        "date",
        "runs",
        "balls_faced",
        "dismissals",
        "legal_balls",
        "runs_conceded",
        "wickets",
        "batting_position",
    ]
    if player_id is None:
        return {
            "player": player,
            "last_n_matches": last_n_matches,
            "matches": pd.DataFrame(columns=columns),
            "summary": {
                "batting": _empty_batting(),
                "bowling": _empty_bowling(),
            },
            "message": NO_DATA,
        }

    frame = _query(
        """
        SELECT
            match_id, date, runs, balls_faced, dismissals,
            legal_balls, runs_conceded, wickets, batting_position
        FROM agg_player_match
        WHERE player_id = ?
        ORDER BY date DESC, match_id DESC
        LIMIT ?
        """,
        (player_id, max(1, int(last_n_matches))),
    )
    if frame.empty:
        return {
            "player": player,
            "last_n_matches": last_n_matches,
            "matches": pd.DataFrame(columns=columns),
            "summary": {"batting": _empty_batting(), "bowling": _empty_bowling()},
            "message": NO_DATA,
        }

    batting = _batting_block(
        {
            "runs": int(frame["runs"].sum()),
            "balls_faced": int(frame["balls_faced"].sum()),
            "dismissals": int(frame["dismissals"].sum()),
            "dot_balls": 0,
        },
        config.RELIABILITY_FORM_BALLS,
    )
    bowling = _bowling_block(
        {
            "legal_balls": int(frame["legal_balls"].sum()),
            "runs_conceded": int(frame["runs_conceded"].sum()),
            "wickets": int(frame["wickets"].sum()),
            "dot_balls": 0,
        },
        config.RELIABILITY_FORM_BALLS,
    )
    return {
        "player": player,
        "last_n_matches": int(len(frame)),
        "matches": frame.reset_index(drop=True),
        "summary": {"batting": batting, "bowling": bowling},
        "message": None,
    }


def phase_profile(player: str) -> pd.DataFrame:
    """Return a player's powerplay, middle, and death profile."""
    player_id = _resolve_player_id(player)
    if player_id is None:
        frame = pd.DataFrame(columns=["phase"])
    else:
        frame = _query(
            "SELECT * FROM agg_player_phase WHERE player_id = ?", (player_id,)
        )

    rows: list[dict[str, object]] = []
    for phase in ("powerplay", "middle", "death"):
        match = frame[frame["phase"] == phase] if not frame.empty else frame
        row = match.iloc[0] if not match.empty else {}
        batting = _batting_block(row, config.RELIABILITY_PHASE_BALLS)
        bowling = _bowling_block(row, config.RELIABILITY_PHASE_BALLS)
        rows.append(
            {
                "phase": phase,
                "batting_balls": batting["balls_faced"],
                "batting_runs": batting["runs"],
                "batting_strike_rate": batting["strike_rate"],
                "batting_reliability": batting["reliability"],
                "bowling_balls": bowling["legal_balls"],
                "bowling_runs": bowling["runs_conceded"],
                "bowling_wickets": bowling["wickets"],
                "bowling_economy": bowling["economy"],
                "bowling_reliability": bowling["reliability"],
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Matchups
# ---------------------------------------------------------------------------


def _xi_names(xi: pd.DataFrame | Sequence[str]) -> list[str]:
    """Normalise an XI argument to a list of player names."""
    if isinstance(xi, pd.DataFrame):
        if "player" in xi.columns:
            return [str(value) for value in xi["player"]]
        if "player_name" in xi.columns:
            return [str(value) for value in xi["player_name"]]
        raise ValueError("XI DataFrame must have a `player` or `player_name` column")
    return [str(value) for value in xi]


def _bowling_options(names: Sequence[str], season: int) -> list[str]:
    """Return the players in an XI who are realistic bowling options."""
    if not names:
        return []
    placeholders = ",".join("?" for _ in names)
    frame = _query(
        f"""
        SELECT p.player_name AS player, SUM(s.legal_balls) AS legal_balls
        FROM agg_player_season s
        JOIN players p ON p.player_id = s.player_id
        WHERE s.season_year = ? AND p.player_name IN ({placeholders})
        GROUP BY p.player_name
        """,
        [season, *names],
    )
    if frame.empty:
        return []
    qualified = frame[
        frame["legal_balls"] >= config.PREVIEW_BOWLING_OPTION_MIN_BALLS
    ]["player"].tolist()
    if qualified:
        return qualified
    return frame[frame["legal_balls"] > 0]["player"].tolist()


def _pair_grid(
    batters: Sequence[str], bowlers: Sequence[str], direction: str
) -> pd.DataFrame:
    """Create every batter-bowler pair for one direction."""
    if not batters or not bowlers:
        return pd.DataFrame(columns=MATCHUP_COLUMNS)
    grid = pd.MultiIndex.from_product(
        [list(batters), list(bowlers)], names=["batter", "bowler"]
    ).to_frame(index=False)
    grid["direction"] = direction
    return grid


def _pair_stats(batters: Sequence[str], bowlers: Sequence[str]) -> pd.DataFrame:
    """Load head-to-head rows for every requested pair in one query."""
    if not batters or not bowlers:
        return pd.DataFrame(
            columns=["batter", "bowler", "deliveries", "balls", "runs", "dismissals"]
        )
    batter_placeholders = ",".join("?" for _ in batters)
    bowler_placeholders = ",".join("?" for _ in bowlers)
    return _query(
        f"""
        SELECT
            bp.player_name AS batter,
            bw.player_name AS bowler,
            a.deliveries,
            a.balls,
            a.runs,
            a.dismissals,
            a.boundaries,
            a.sixes,
            a.dot_balls
        FROM agg_batter_bowler a
        JOIN players bp ON bp.player_id = a.batter_id
        JOIN players bw ON bw.player_id = a.bowler_id
        WHERE bp.player_name IN ({batter_placeholders})
          AND bw.player_name IN ({bowler_placeholders})
        """,
        [*batters, *bowlers],
    )


def matchup_matrix(
    xi_a: pd.DataFrame | Sequence[str],
    xi_b: pd.DataFrame | Sequence[str],
    season: int | None = None,
) -> pd.DataFrame:
    """Return batter-vs-bowler stats for both XI directions.

    Every pair is returned, including pairs with no history, so the UI can
    show a neutral `No data` row instead of failing.
    """
    season = _latest_season() if season is None else int(season)
    names_a = _xi_names(xi_a)
    names_b = _xi_names(xi_b)
    bowlers_a = _bowling_options(names_a, season)
    bowlers_b = _bowling_options(names_b, season)

    directions = [
        ("A batting vs B bowling", names_a, bowlers_b),
        ("B batting vs A bowling", names_b, bowlers_a),
    ]
    frames: list[pd.DataFrame] = []
    for direction, batters, bowlers in directions:
        grid = _pair_grid(batters, bowlers, direction)
        if grid.empty:
            continue
        stats = _pair_stats(batters, bowlers)
        merged = grid.merge(stats, on=["batter", "bowler"], how="left")
        frames.append(merged)

    if not frames:
        return pd.DataFrame(columns=MATCHUP_COLUMNS)

    combined = pd.concat(frames, ignore_index=True)
    for column in [
        "deliveries",
        "balls",
        "runs",
        "dismissals",
        "boundaries",
        "sixes",
        "dot_balls",
    ]:
        combined[column] = combined[column].fillna(0).astype(int)
    combined["strike_rate"] = [
        strike_rate(runs, balls)
        for runs, balls in zip(combined["runs"], combined["balls"])
    ]
    combined["dot_ball_pct"] = [
        safe_divide(dots, balls, scale=100.0)
        for dots, balls in zip(combined["dot_balls"], combined["balls"])
    ]
    combined["reliability"] = [
        reliability_tag(balls, config.RELIABILITY_BATTER_BOWLER_BALLS)
        for balls in combined["balls"]
    ]
    return combined[MATCHUP_COLUMNS]


def key_matchups(
    xi_a: pd.DataFrame | Sequence[str],
    xi_b: pd.DataFrame | Sequence[str],
    n: int | None = None,
) -> pd.DataFrame:
    """Return the most decisive matchups in both XI directions."""
    matchups = matchup_matrix(xi_a, xi_b)
    return _top_matchups(matchups, config.PREVIEW_TOP_MATCHUPS if n is None else n)


# ---------------------------------------------------------------------------
# Rule-based advantages and disadvantages
# ---------------------------------------------------------------------------


def _item(
    kind: str,
    rule: str,
    reason: str,
    sample_size: int,
    sample_label: str,
    reliability: str,
) -> dict[str, object]:
    """Build one advantage, disadvantage, or neutral note."""
    return {
        "kind": kind,
        "rule": rule,
        "reason": reason,
        "sample_size": int(sample_size),
        "sample": f"{int(sample_size)} {sample_label}",
        "reliability": reliability,
    }


def _rate_rule(
    items: dict[str, list[dict[str, object]]],
    rule: str,
    label: str,
    observed: float | None,
    baseline: float | None,
    sample_size: int,
    sample_label: str,
    reliability: str,
    higher_is_better: bool,
) -> None:
    """Compare a context rate with the career rate using one transparent rule."""
    if reliability != RELIABLE or observed is None or baseline is None or baseline == 0:
        items["neutral"].append(
            _item(
                "neutral",
                rule,
                f"{label} has a {reliability.lower()} sample, so it is treated as neutral.",
                sample_size,
                sample_label,
                reliability,
            )
        )
        return

    delta = (observed - baseline) / baseline * 100.0
    threshold = config.ADVANTAGE_RATE_DELTA_PCT
    better = delta >= threshold if higher_is_better else delta <= -threshold
    worse = delta <= -threshold if higher_is_better else delta >= threshold
    direction = "above" if delta >= 0 else "below"
    reason = (
        f"{label} is {abs(delta):.1f}% {direction} the player's career rate "
        f"({observed:.2f} vs {baseline:.2f})."
    )
    if better:
        items["advantages"].append(
            _item("advantage", rule, reason, sample_size, sample_label, reliability)
        )
    elif worse:
        items["disadvantages"].append(
            _item("disadvantage", rule, reason, sample_size, sample_label, reliability)
        )
    else:
        items["neutral"].append(
            _item("neutral", rule, reason, sample_size, sample_label, reliability)
        )


def _career_baseline(player_id: int | None) -> dict[str, object]:
    """Return career totals for one player, or zeros."""
    if player_id is None:
        return {}
    frame = _query(
        "SELECT * FROM agg_player_career WHERE player_id = ?", (player_id,)
    )
    return {} if frame.empty else frame.iloc[0].to_dict()


def _matchup_rules(
    items: dict[str, list[dict[str, object]]],
    player: str,
    opp_xi: Sequence[str],
    career: dict[str, object],
    role: str,
) -> pd.DataFrame:
    """Apply batter-vs-bowler and bowler-vs-batter rules against the opposition."""
    player_id = _resolve_player_id(player)
    if player_id is None or not opp_xi:
        return pd.DataFrame(columns=MATCHUP_COLUMNS)

    opp_ids = {}
    for name in opp_xi:
        opp_id = _resolve_player_id(name)
        if opp_id is not None:
            opp_ids[name] = opp_id
    if not opp_ids:
        return pd.DataFrame(columns=MATCHUP_COLUMNS)

    placeholders = ",".join("?" for _ in opp_ids)
    if role in {"batter", "all-rounder"}:
        rows = _query(
            f"""
            SELECT
                bw.player_name AS opponent,
                a.balls,
                a.runs,
                a.dismissals,
                a.dot_balls
            FROM agg_batter_bowler a
            JOIN players bw ON bw.player_id = a.bowler_id
            WHERE a.batter_id = ? AND a.bowler_id IN ({placeholders})
            """,
            [player_id, *opp_ids.values()],
        )
        career_sr = strike_rate(
            _as_int(career.get("runs")), _as_int(career.get("balls_faced"))
        )
        for _, row in rows.iterrows():
            balls = _as_int(row["balls"])
            if balls <= 0:
                continue
            reliability = reliability_tag(
                balls, config.RELIABILITY_BATTER_BOWLER_BALLS
            )
            opponent = row["opponent"]
            if reliability != RELIABLE:
                items["neutral"].append(
                    _item(
                        "neutral",
                        "batter_vs_bowler_sample",
                        f"Only {balls} balls against {opponent}; sample is "
                        f"{reliability.lower()}.",
                        balls,
                        "balls",
                        reliability,
                    )
                )
                continue
            dismissals = _as_int(row["dismissals"])
            observed_sr = strike_rate(_as_int(row["runs"]), balls)
            if dismissals >= config.ADVANTAGE_DOMINANCE_DISMISSALS:
                items["disadvantages"].append(
                    _item(
                        "disadvantage",
                        "batter_dismissed_by_bowler",
                        f"Dismissed {dismissals} times by {opponent} in {balls} balls.",
                        balls,
                        "balls",
                        reliability,
                    )
                )
            elif (
                observed_sr is not None
                and career_sr is not None
                and observed_sr >= career_sr * config.ADVANTAGE_MATCHUP_SR_MULTIPLIER
            ):
                items["advantages"].append(
                    _item(
                        "advantage",
                        "batter_dominates_bowler",
                        f"Strike rate {observed_sr:.2f} vs {opponent} is at least "
                        f"{config.ADVANTAGE_MATCHUP_SR_MULTIPLIER:.2f}x career "
                        f"({career_sr:.2f}).",
                        balls,
                        "balls",
                        reliability,
                    )
                )

    if role in {"bowler", "all-rounder"}:
        rows = _query(
            f"""
            SELECT
                bp.player_name AS opponent,
                a.balls,
                a.runs,
                a.dismissals
            FROM agg_batter_bowler a
            JOIN players bp ON bp.player_id = a.batter_id
            WHERE a.bowler_id = ? AND a.batter_id IN ({placeholders})
            """,
            [player_id, *opp_ids.values()],
        )
        career_econ = economy(
            _as_int(career.get("runs_conceded")), _as_int(career.get("legal_balls"))
        )
        for _, row in rows.iterrows():
            balls = _as_int(row["balls"])
            if balls <= 0:
                continue
            reliability = reliability_tag(balls, config.RELIABILITY_BATTER_BOWLER_BALLS)
            opponent = row["opponent"]
            if reliability != RELIABLE:
                items["neutral"].append(
                    _item(
                        "neutral",
                        "bowler_vs_batter_sample",
                        f"Only {balls} balls against {opponent}; sample is "
                        f"{reliability.lower()}.",
                        balls,
                        "balls",
                        reliability,
                    )
                )
                continue
            dismissals = _as_int(row["dismissals"])
            observed_econ = economy(_as_int(row["runs"]), balls)
            if dismissals >= config.ADVANTAGE_DOMINANCE_DISMISSALS:
                items["advantages"].append(
                    _item(
                        "advantage",
                        "bowler_dismisses_batter",
                        f"Dismissed {opponent} {dismissals} times in {balls} balls.",
                        balls,
                        "balls",
                        reliability,
                    )
                )
            elif (
                observed_econ is not None
                and career_econ is not None
                and observed_econ <= career_econ * (1 - config.ADVANTAGE_RATE_DELTA_PCT / 100)
            ):
                items["advantages"].append(
                    _item(
                        "advantage",
                        "bowler_economical_vs_batter",
                        f"Economy {observed_econ:.2f} vs {opponent} is at least "
                        f"{config.ADVANTAGE_RATE_DELTA_PCT:.0f}% better than career "
                        f"({career_econ:.2f}).",
                        balls,
                        "balls",
                        reliability,
                    )
                )

    return pd.DataFrame(columns=MATCHUP_COLUMNS)


def player_card(
    player: str,
    team: str,
    opp_team: str,
    venue: str,
    opp_xi: Sequence[str] | None = None,
) -> dict[str, object]:
    """Build a complete preview card for one player.

    Returns stats, sample sizes, and rule-based advantages, disadvantages,
    and neutral notes. Unknown players return a card with a message instead
    of raising an exception.
    """
    player_id = _resolve_player_id(player)
    if player_id is None:
        return {
            "player": player,
            "team": team,
            "opponent": opp_team,
            "venue": venue,
            "role": "unknown",
            "career": _empty_batting() | _empty_bowling(),
            "season": _empty_batting() | _empty_bowling(),
            "venue_stats": player_at_venue(player, venue),
            "vs_team": player_vs_team(player, opp_team),
            "form": player_form(player),
            "phase": phase_profile(player),
            "matchups": pd.DataFrame(columns=MATCHUP_COLUMNS),
            "advantages": [],
            "disadvantages": [],
            "neutral": [],
            "message": NO_DATA,
        }

    role = player_role(player)
    career_row = _career_baseline(player_id)
    career = _batting_block(career_row, config.RELIABILITY_BATTER_TEAM_BALLS) | _bowling_block(
        career_row, config.RELIABILITY_BOWLER_BALLS
    )
    season_row = _query(
        """
        SELECT s.*
        FROM agg_player_season s
        JOIN teams t ON t.team_id = s.team_id
        WHERE s.player_id = ? AND s.season_year = ?
          AND t.team_name = ? COLLATE NOCASE
        """,
        (player_id, _latest_season(), team),
    )
    season = (
        _batting_block(season_row.iloc[0], config.RELIABILITY_BATTER_TEAM_BALLS)
        | _bowling_block(season_row.iloc[0], config.RELIABILITY_BOWLER_BALLS)
        if not season_row.empty
        else _empty_batting() | _empty_bowling()
    )
    venue_stats = player_at_venue(player, venue)
    vs_team = player_vs_team(player, opp_team)
    form = player_form(player)
    phase = phase_profile(player)
    all_stadiums = _is_all_stadiums(venue)

    if opp_xi is None:
        opp_xi = list(likely_xi(opp_team)["xi"].get("player", []))

    items: dict[str, list[dict[str, object]]] = {
        "advantages": [],
        "disadvantages": [],
        "neutral": [],
    }
    career_sr = strike_rate(
        _as_int(career_row.get("runs")), _as_int(career_row.get("balls_faced"))
    )
    career_econ = economy(
        _as_int(career_row.get("runs_conceded")),
        _as_int(career_row.get("legal_balls")),
    )

    if role in {"batter", "all-rounder"}:
        if all_stadiums:
            items["neutral"].append(
                _item(
                    "neutral",
                    "venue_not_selected",
                    "Venue not selected, so venue-based batting rules are skipped.",
                    0,
                    "balls",
                    NO_DATA,
                )
            )
        else:
            _rate_rule(
                items,
                "batting_strike_rate_at_venue",
                f"Strike rate at {venue}",
                venue_stats["batting"]["strike_rate"],
                career_sr,
                venue_stats["batting"]["sample_size"],
                "balls",
                venue_stats["batting"]["reliability"],
                True,
            )
        _rate_rule(
            items,
            "batting_strike_rate_vs_team",
            f"Strike rate vs {opp_team}",
            vs_team["batting"]["strike_rate"],
            career_sr,
            vs_team["batting"]["sample_size"],
            "balls",
            vs_team["batting"]["reliability"],
            True,
        )
        _rate_rule(
            items,
            "batting_strike_rate_in_form",
            "Recent-form strike rate",
            form["summary"]["batting"]["strike_rate"],
            career_sr,
            form["summary"]["batting"]["sample_size"],
            "balls",
            form["summary"]["batting"]["reliability"],
            True,
        )

    if role in {"bowler", "all-rounder"}:
        if all_stadiums:
            items["neutral"].append(
                _item(
                    "neutral",
                    "venue_not_selected",
                    "Venue not selected, so venue-based bowling rules are skipped.",
                    0,
                    "legal balls",
                    NO_DATA,
                )
            )
        else:
            _rate_rule(
                items,
                "bowling_economy_at_venue",
                f"Economy at {venue}",
                venue_stats["bowling"]["economy"],
                career_econ,
                venue_stats["bowling"]["sample_size"],
                "legal balls",
                venue_stats["bowling"]["reliability"],
                False,
            )
        _rate_rule(
            items,
            "bowling_economy_vs_team",
            f"Economy vs {opp_team}",
            vs_team["bowling"]["economy"],
            career_econ,
            vs_team["bowling"]["sample_size"],
            "legal balls",
            vs_team["bowling"]["reliability"],
            False,
        )
        phase_rows = phase[phase["bowling_reliability"] == RELIABLE]
        if not phase_rows.empty:
            best = phase_rows.loc[phase_rows["bowling_economy"].idxmin()]
            if (
                career_econ is not None
                and best["bowling_economy"] is not None
                and best["bowling_economy"]
                <= career_econ * (1 - config.ADVANTAGE_RATE_DELTA_PCT / 100)
            ):
                items["advantages"].append(
                    _item(
                        "advantage",
                        "bowling_best_phase",
                        f"{best['phase'].title()} economy "
                        f"{best['bowling_economy']:.2f} is at least "
                        f"{config.ADVANTAGE_RATE_DELTA_PCT:.0f}% better than career "
                        f"({career_econ:.2f}).",
                        _as_int(best["bowling_balls"]),
                        "legal balls",
                        RELIABLE,
                    )
                )
        else:
            items["neutral"].append(
                _item(
                    "neutral",
                    "bowling_best_phase",
                    "No phase has a reliable bowling sample.",
                    0,
                    "legal balls",
                    NO_DATA,
                )
            )

    matchups = _matchup_rules(items, player, list(opp_xi), career_row, role)
    message = None
    if role == "unknown":
        message = "Not enough batting or bowling data to classify this player."

    return {
        "player": player,
        "team": team,
        "opponent": opp_team,
        "venue": venue,
        "role": role,
        "career": career,
        "season": season,
        "venue_stats": venue_stats,
        "vs_team": vs_team,
        "form": form,
        "phase": phase,
        "matchups": matchups,
        "advantages": items["advantages"],
        "disadvantages": items["disadvantages"],
        "neutral": items["neutral"],
        "message": message,
    }


# ---------------------------------------------------------------------------
# Team preview
# ---------------------------------------------------------------------------


def _head_to_head(
    team1_id: int, team2_id: int, venue_id: int | None = None
) -> dict[str, object]:
    """Return a head-to-head record, optionally limited to one venue.

    ``wins_team1`` and ``wins_team2`` include super-over wins, because the
    super over decides the match. ``ties`` counts only matches with no winner
    at all, and ``super_over`` reports how many wins came from a super over.
    ``wins + ties + no_results = matches`` always holds. Reliability uses
    decided matches so a small venue sample is never treated as strong.
    """
    venue_clause = " AND venue_id = ?" if venue_id is not None else ""
    params: list[object] = [
        team1_id,
        team2_id,
        team1_id,
        team2_id,
        team2_id,
        team1_id,
    ]
    if venue_id is not None:
        params.append(venue_id)

    summary = _query(
        f"""
        SELECT
            COUNT(*) AS matches,
            SUM(CASE WHEN result_type = 'no_result' THEN 1 ELSE 0 END) AS no_results,
            SUM(CASE WHEN result_type = 'tie' THEN 1 ELSE 0 END) AS ties,
            SUM(CASE WHEN result_type = 'tie_so' THEN 1 ELSE 0 END) AS super_over,
            SUM(CASE WHEN winner_id = ? THEN 1 ELSE 0 END) AS wins_team1,
            SUM(CASE WHEN winner_id = ? THEN 1 ELSE 0 END) AS wins_team2
        FROM matches
        WHERE (
                (team1_id = ? AND team2_id = ?)
             OR (team1_id = ? AND team2_id = ?)
        ){venue_clause}
        """,
        tuple(params),
    )
    recent = _query(
        f"""
        SELECT date, venue_id, team1_id, team2_id, winner_id, result_type,
               margin_type, result_margin
        FROM matches
        WHERE (
                (team1_id = ? AND team2_id = ?)
             OR (team1_id = ? AND team2_id = ?)
        ){venue_clause}
        ORDER BY date DESC, match_id DESC
        LIMIT 5
        """,
        (
            team1_id,
            team2_id,
            team2_id,
            team1_id,
            *((venue_id,) if venue_id is not None else ()),
        ),
    )

    row = {} if summary.empty else summary.iloc[0].to_dict()
    wins1 = int(row.get("wins_team1") or 0)
    wins2 = int(row.get("wins_team2") or 0)
    decided = wins1 + wins2
    row["decided_matches"] = decided
    row["win_pct_team1"] = (
        round(100.0 * wins1 / decided, 2) if decided else None
    )
    row["win_pct_team2"] = (
        round(100.0 * wins2 / decided, 2) if decided else None
    )
    return {
        "summary": row,
        "recent": recent,
        "reliability": reliability_tag(
            decided, config.RELIABILITY_HEAD_TO_HEAD_MATCHES
        ),
        "venue_id": venue_id,
        "has_matches": int(row.get("matches") or 0) > 0,
    }


def _venue_toss_trend(venue_id: int) -> pd.DataFrame:
    """Return toss-decision counts and win rates at a venue."""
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


def _venue_stats(venue_id: int) -> dict[str, object]:
    """Return precomputed venue stats as one dictionary."""
    frame = _query(
        """
        SELECT
            v.venue,
            v.city,
            a.matches,
            a.avg_first_innings,
            a.avg_second_innings,
            a.lowest_first_innings,
            a.highest_first_innings,
            a.chases,
            a.chase_win_pct
        FROM agg_venue a
        JOIN venues v ON v.venue_id = a.venue_id
        WHERE a.venue_id = ?
        """,
        (venue_id,),
    )
    return {} if frame.empty else frame.iloc[0].to_dict()


def _recent_results(team_id: int, limit: int = 5) -> pd.DataFrame:
    """Return a team's recent match results."""
    frame = _query(
        """
        SELECT
            date,
            CASE WHEN team1_id = ? THEN team2_id ELSE team1_id END AS opponent_id,
            winner_id,
            result_type,
            margin_type,
            result_margin
        FROM matches
        WHERE team1_id = ? OR team2_id = ?
        ORDER BY date DESC, match_id DESC
        LIMIT ?
        """,
        (team_id, team_id, team_id, limit),
    )
    if frame.empty:
        return frame
    opponent_ids = frame["opponent_id"].astype(int).tolist()
    team_names = {}
    if opponent_ids:
        placeholders = ",".join("?" for _ in opponent_ids)
        names = _query(
            f"SELECT team_id, team_name FROM teams WHERE team_id IN ({placeholders})",
            opponent_ids,
        )
        team_names = dict(zip(names["team_id"], names["team_name"]))
    frame["opponent"] = frame["opponent_id"].map(team_names)
    frame["result"] = [
        "No result"
        if result_type == "no_result"
        else ("Won" if winner_id == team_id else "Lost")
        for winner_id, result_type in zip(frame["winner_id"], frame["result_type"])
    ]
    return frame[
        ["date", "opponent", "result", "result_type", "margin_type", "result_margin"]
    ]


def _top_matchups(matchups: pd.DataFrame, n: int) -> pd.DataFrame:
    """Return the n most decisive matchups in each direction.

    Pairs with real ball-by-ball history are preferred. If a direction has no
    history at all, the zero-ball pairs are kept so the UI can show a clear
    "no data" row instead of an empty section.
    """
    if matchups.empty:
        return matchups
    frames = []
    for _, group in matchups.groupby("direction", sort=False):
        with_history = group[group["balls"] > 0]
        candidates = with_history if not with_history.empty else group
        ranked = candidates.sort_values(
            ["dismissals", "balls", "runs"], ascending=False
        ).head(n)
        frames.append(ranked)
    return pd.concat(frames, ignore_index=True)


def team_venue_breakdown(team1: str, team2: str) -> pd.DataFrame:
    """Return each team's record at every stadium they played at.

    One row per stadium and team, with matches, wins, win %, the average score
    when batting first, and the average chase score. Reliability uses the
    number of decided matches at that stadium (`RELIABILITY_TEAM_VENUE_MATCHES`).
    """
    team1_id = _resolve_team_id(team1)
    team2_id = _resolve_team_id(team2)
    columns = [
        "venue",
        "team",
        "matches",
        "wins",
        "losses",
        "no_results",
        "decided_matches",
        "win_pct",
        "avg_first_innings",
        "avg_chase",
        "reliability",
    ]
    if team1_id is None or team2_id is None:
        return pd.DataFrame(columns=columns)

    frame = _query(
        """
        WITH team_matches AS (
            SELECT match_id, venue_id, result_type, winner_id, team1_id, team2_id
            FROM matches
            WHERE team1_id IN (?, ?) OR team2_id IN (?, ?)
        ),
        scores AS (
            SELECT
                d.match_id,
                d.batting_team_id,
                d.innings,
                SUM(d.total_runs) AS score
            FROM deliveries d
            JOIN team_matches tm ON tm.match_id = d.match_id
            WHERE d.is_super_over = 0
            GROUP BY d.match_id, d.batting_team_id, d.innings
        ),
        per_team AS (
            SELECT tm.match_id, tm.venue_id, t.team_id, tm.winner_id, tm.result_type
            FROM team_matches tm
            JOIN teams t ON t.team_id IN (tm.team1_id, tm.team2_id)
            WHERE t.team_id IN (?, ?)
        )
        SELECT
            v.venue,
            t.team_name AS team,
            COUNT(*) AS matches,
            SUM(CASE WHEN pt.winner_id = pt.team_id THEN 1 ELSE 0 END) AS wins,
            SUM(
                CASE
                    WHEN pt.result_type <> 'no_result'
                     AND pt.winner_id <> pt.team_id
                    THEN 1 ELSE 0
                END
            ) AS losses,
            SUM(CASE WHEN pt.result_type = 'no_result' THEN 1 ELSE 0 END) AS no_results,
            SUM(CASE WHEN pt.result_type <> 'no_result' THEN 1 ELSE 0 END) AS decided_matches,
            ROUND(AVG(CASE WHEN s.innings = 1 THEN s.score END), 1) AS avg_first_innings,
            ROUND(AVG(CASE WHEN s.innings = 2 THEN s.score END), 1) AS avg_chase
        FROM per_team pt
        JOIN teams t ON t.team_id = pt.team_id
        JOIN venues v ON v.venue_id = pt.venue_id
        LEFT JOIN scores s
            ON s.match_id = pt.match_id
           AND s.batting_team_id = pt.team_id
        GROUP BY v.venue, t.team_name
        ORDER BY v.venue, t.team_name
        """,
        (team1_id, team2_id, team1_id, team2_id, team1_id, team2_id),
    )
    if frame.empty:
        return pd.DataFrame(columns=columns)

    frame["win_pct"] = (
        100.0 * frame["wins"] / frame["decided_matches"].where(frame["decided_matches"] > 0)
    ).round(2)
    frame["reliability"] = [
        reliability_tag(int(decided), config.RELIABILITY_TEAM_VENUE_MATCHES)
        for decided in frame["decided_matches"]
    ]
    return frame[columns]



def team_preview(team1: str, team2: str, venue: str | None = None) -> dict[str, object]:
    """Build the pre-match team preview for two teams.

    ``venue`` may be the ``ALL_STADIUMS_LABEL`` sentinel (or ``None``). In that
    case the overall head-to-head, recent form, XI, and matchups still work,
    a stadium-by-stadium breakdown is added, and venue-only numbers are left
    empty instead of being guessed.
    """
    team1_id = _resolve_team_id(team1)
    team2_id = _resolve_team_id(team2)
    if team1_id is None or team2_id is None:
        missing = team1 if team1_id is None else team2
        return {
            "team1": team1,
            "team2": team2,
            "venue": venue,
            "message": f"No history for {missing!r}. Add a squad override to preview it.",
        }

    all_stadiums = _is_all_stadiums(venue)
    venue_id = None if all_stadiums else _resolve_venue_id(str(venue))
    if not all_stadiums and venue_id is None:
        return {
            "team1": team1,
            "team2": team2,
            "venue": venue,
            "message": f"Unknown venue: {venue!r}.",
        }

    xi1 = likely_xi(team1)["xi"]
    xi2 = likely_xi(team2)["xi"]
    matchups = matchup_matrix(xi1, xi2)
    venue_name = config.ALL_STADIUMS_LABEL if all_stadiums else (_venue_name(venue_id) or venue)
    overall_h2h = _head_to_head(team1_id, team2_id)
    at_venue_h2h = (
        None if all_stadiums else _head_to_head(team1_id, team2_id, venue_id)
    )

    return {
        "team1": team1,
        "team2": team2,
        "venue": venue_name,
        "all_stadiums": all_stadiums,
        # `head_to_head` is kept as an overall alias for older callers.
        "head_to_head": overall_h2h,
        "head_to_head_overall": overall_h2h,
        "head_to_head_at_venue": at_venue_h2h,
        "venue_stats": {} if all_stadiums else _venue_stats(venue_id),
        "toss_trend": (
            pd.DataFrame(columns=["toss_decision", "decided_matches"])
            if all_stadiums
            else _venue_toss_trend(venue_id)
        ),
        "venue_breakdown": (
            team_venue_breakdown(team1, team2)
            if all_stadiums
            else pd.DataFrame()
        ),
        "recent_form": {
            team1: _recent_results(team1_id),
            team2: _recent_results(team2_id),
        },
        "key_matchups": _top_matchups(matchups, config.PREVIEW_TOP_MATCHUPS),
        "xi": {team1: xi1, team2: xi2},
        "message": None,
    }


__all__ = [
    "ALL_STADIUMS_LABEL",
    "LIMITED",
    "NO_DATA",
    "RELIABLE",
    "active_teams",
    "key_matchups",
    "likely_xi",
    "matchup_matrix",
    "phase_profile",
    "player_at_venue",
    "player_card",
    "player_form",
    "player_role",
    "player_vs_team",
    "reliability_tag",
    "team_preview",
    "team_venue_breakdown",
]
