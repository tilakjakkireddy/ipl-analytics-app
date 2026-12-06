"""Central paths and environment configuration for the project.

All paths are resolved from the project root so scripts behave the same no
matter which directory they are launched from.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Load optional local settings. .env is git-ignored and never printed.
load_dotenv(PROJECT_ROOT / ".env")


def _resolve_path(env_var: str, default: Path) -> Path:
    """Return an absolute path from an env var, or the default."""
    value = os.getenv(env_var)
    if not value:
        return default
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = _resolve_path("DATA_RAW_DIR", DATA_DIR / "raw")
CLEAN_DIR = _resolve_path("DATA_CLEAN_DIR", DATA_DIR / "clean")

MATCHES_DIR = RAW_DIR / "matches"
ARCHIVE_PATH = RAW_DIR / "ipl_male_csv2.zip"
CLEAN_DATA_PATH = CLEAN_DIR / "ipl_ball_by_ball.csv"

# SQLite database and the compact app dataset built in Phase 2.
DB_PATH = _resolve_path("IPL_DB_PATH", DATA_DIR / "ipl.db")
APP_DATA_DIR = _resolve_path("APP_DATA_DIR", DATA_DIR / "app")
APP_DATA_PATH = APP_DATA_DIR / "ipl_app.db"

SQL_DIR = PROJECT_ROOT / "sql"

# Phase 3b: match-preview engine settings.
# Optional CSV with columns `team,player`; when present it replaces the
# auto-detected squad pool for the teams it lists. See docs/squad_update.md.
SQUAD_OVERRIDE_PATH = _resolve_path(
    "SQUAD_OVERRIDE_PATH", DATA_DIR / "squads" / "squad_override.csv"
)

# Phase 4b: player display names and photos. The CSV is small and tracked; the
# cache folder holds raw API responses and is git-ignored.
PLAYERS_DIR = DATA_DIR / "players"
PLAYER_PROFILES_PATH = PLAYERS_DIR / "player_profiles.csv"
PLAYER_NAME_OVERRIDES_PATH = PLAYERS_DIR / "name_overrides.csv"
PLAYER_PROFILE_CACHE_DIR = PLAYERS_DIR / "cache"

# "All stadiums" is a UI sentinel: venue-specific rules are skipped instead of
# being guessed. Keep the exact label in one place so data and UI agree.
ALL_STADIUMS_LABEL = "All stadiums"

# Team-at-venue reliability: matches needed before a venue split is reliable.
RELIABILITY_TEAM_VENUE_MATCHES = 5

# Head-to-head reliability: decided matches needed before the split is strong.
RELIABILITY_HEAD_TO_HEAD_MATCHES = 5

# XI selection: ranking weight and balance constraints.
PREVIEW_LAST_FIVE_BONUS = 2.0       # extra weight per appearance in the last 5
PREVIEW_MIN_BATTERS = 6             # players with a batting role
PREVIEW_MIN_BOWLING_OPTIONS = 5     # players with a bowling role
PREVIEW_BATTER_MIN_BALLS = 60       # season balls to count as a batting option
PREVIEW_BOWLING_OPTION_MIN_BALLS = 60  # season legal balls to count as a bowler
PREVIEW_TOP_MATCHUPS = 5            # matchups shown per direction

# Squad pool window: the XI is picked from the latest two seasons so a player
# who missed the newest season through injury is not dropped automatically.
# Weights are indexed by season offset (0 = latest season, 1 = prior season).
# The latest season always carries the larger weight.
PREVIEW_POOL_SEASONS = 2
PREVIEW_SEASON_WEIGHTS = {0: 1.0, 1: 0.6}

# Role classification (career balls).
ROLE_ALL_ROUNDER_BALLS = 300
ROLE_ALL_ROUNDER_RATIO = 0.4   # smaller volume must be >= 40% of the larger
ROLE_BATTER_BALLS = 200
ROLE_BOWLER_BALLS = 200
ROLE_TOP_ORDER_POSITION = 6

# Reliability tags: a sample at or above the threshold is "Reliable".
RELIABILITY_BATTER_VENUE_BALLS = 60
RELIABILITY_BATTER_TEAM_BALLS = 60
RELIABILITY_BATTER_BOWLER_BALLS = 12
RELIABILITY_BOWLER_BALLS = 24
RELIABILITY_FORM_BALLS = 30
RELIABILITY_PHASE_BALLS = 30

# Advantage rules: percentage difference needed to call a split better/worse.
ADVANTAGE_RATE_DELTA_PCT = 10.0
ADVANTAGE_DOMINANCE_DISMISSALS = 3
ADVANTAGE_MATCHUP_SR_MULTIPLIER = 1.25

# Home grounds used by the Team Analysis page. A match is "home" when the
# venue city is listed for that franchise, otherwise it is away or neutral.
# Multiple cities cover teams that use a second home ground.
IPL_HOME_CITIES = {
    "Chennai Super Kings": ("Chennai",),
    "Deccan Chargers": ("Hyderabad",),
    "Delhi Capitals": ("Delhi",),
    "Gujarat Lions": ("Rajkot",),
    "Gujarat Titans": ("Ahmedabad",),
    "Kochi Tuskers Kerala": ("Kochi",),
    "Kolkata Knight Riders": ("Kolkata",),
    "Lucknow Super Giants": ("Lucknow",),
    "Mumbai Indians": ("Mumbai", "Navi Mumbai"),
    "Punjab Kings": ("Mohali", "Chandigarh", "New Chandigarh", "Dharamsala"),
    "Pune Warriors": ("Pune",),
    "Rajasthan Royals": ("Jaipur", "Guwahati"),
    "Rising Pune Supergiant": ("Pune",),
    "Royal Challengers Bengaluru": ("Bangalore", "Bengaluru"),
    "Sunrisers Hyderabad": ("Hyderabad",),
}

DOCS_DIR = PROJECT_ROOT / "docs"
PLAYER_PROFILE_REPORT = DOCS_DIR / "player_profiles.md"
EXPLORATION_DOC = DOCS_DIR / "data_exploration.md"
CLEANING_DOC = DOCS_DIR / "cleaning_report.md"
DATABASE_SCHEMA_DOC = DOCS_DIR / "database_schema.md"
SQL_RESULTS_DOC = DOCS_DIR / "sql_results.md"


def ensure_directories() -> None:
    """Create the folders the pipeline writes to."""
    for path in (RAW_DIR, CLEAN_DIR, MATCHES_DIR, DOCS_DIR, APP_DATA_DIR, PLAYERS_DIR):
        path.mkdir(parents=True, exist_ok=True)
