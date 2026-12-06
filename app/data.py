"""Cached data access for the Streamlit app.

The UI never writes SQL. Every function below delegates to ``src.metrics`` or
``src.preview`` and caches the result for the session. Heavy tables are only
queried when a page asks for them, which keeps the app inside the ~1 GB
Streamlit Cloud memory budget.
"""

from __future__ import annotations

from typing import Iterable

import pandas as pd
import streamlit as st

from src import metrics, preview
from src.config import ALL_STADIUMS_LABEL


@st.cache_data(show_spinner=False, ttl=3600, max_entries=8)
def seasons() -> pd.DataFrame:
    return metrics.seasons()


def season_options() -> list[int]:
    """Return the season years available in the database."""
    return [int(value) for value in seasons()["season_year"].tolist()]


def season_bounds() -> tuple[int, int]:
    """Return the first and latest season."""
    values = season_options()
    return min(values), max(values)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=8)
def active_teams() -> pd.DataFrame:
    return preview.active_teams()


def active_team_names() -> list[str]:
    return sorted(active_teams()["team"].tolist())


@st.cache_data(show_spinner=False, ttl=3600, max_entries=8)
def all_teams() -> pd.DataFrame:
    return metrics.teams()


def team_options(include_all: bool = False) -> list[str]:
    """Return active teams by default, or every historic franchise."""
    if include_all:
        return sorted(all_teams()["team"].tolist())
    return active_team_names()


@st.cache_data(show_spinner=False, ttl=3600, max_entries=8)
def venues() -> pd.DataFrame:
    frame = metrics.venues()
    return frame[frame["matches"] > 0].reset_index(drop=True)


def venue_options(include_all_stadiums: bool = False) -> list[str]:
    """Return venue names; optionally prepend the 'All stadiums' sentinel."""
    names = venues()["venue"].tolist()
    return [ALL_STADIUMS_LABEL, *names] if include_all_stadiums else names


@st.cache_data(show_spinner=False, ttl=3600, max_entries=8)
def player_directory() -> pd.DataFrame:
    return metrics.player_directory()


def player_names() -> list[str]:
    """Return internal player keys (Cricsheet short names), sorted by full name."""
    return player_directory()["player"].dropna().tolist()


@st.cache_data(show_spinner=False, ttl=3600, max_entries=4)
def player_profiles() -> pd.DataFrame:
    return metrics.player_profiles()


@st.cache_data(show_spinner=False, ttl=3600, max_entries=2)
def profile_lookup() -> dict[str, dict[str, str]]:
    """Return player_key -> profile fields, for fast display-name lookups."""
    frame = player_profiles()
    if frame.empty:
        return {}
    return {
        str(row["player_key"]): {
            "display_name": str(row.get("display_name") or row["player_key"]),
            "short_name": str(row.get("short_name") or row["player_key"]),
            "image_url": str(row.get("image_url") or ""),
            "image_credit_url": str(row.get("image_credit_url") or ""),
            "image_license": str(row.get("image_license") or ""),
            "source": str(row.get("source") or ""),
        }
        for row in frame.to_dict("records")
    }


def display_name(player_key: str) -> str:
    """Return the full display name, falling back to the short key."""
    profile = profile_lookup().get(str(player_key), {})
    return profile.get("display_name") or str(player_key)


def short_name(player_key: str) -> str:
    """Return the Cricsheet short name used as the internal key."""
    return str(player_key)


def display_label(player_key: str) -> str:
    """Return a search-box label: full name plus short name when different."""
    full = display_name(player_key)
    short = short_name(player_key)
    return full if full == short else f"{full} · {short}"


def image_url(player_key: str) -> str:
    """Return a player photo URL, or an empty string when none is available."""
    return profile_lookup().get(str(player_key), {}).get("image_url", "")


def image_credit(player_key: str) -> tuple[str, str]:
    """Return (credit URL, licence) for a player photo."""
    profile = profile_lookup().get(str(player_key), {})
    return profile.get("image_credit_url", ""), profile.get("image_license", "")


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def data_freshness() -> dict[str, object]:
    return metrics.data_freshness()


# ---------------------------------------------------------------------------
# Team and venue views
# ---------------------------------------------------------------------------


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def team_summary(
    season_start: int | None = None,
    season_end: int | None = None,
    min_matches: int = 0,
) -> pd.DataFrame:
    return metrics.team_summary(
        season_start=season_start, season_end=season_end, min_matches=min_matches
    )


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def toss_impact(season_start: int | None = None, season_end: int | None = None) -> pd.DataFrame:
    return metrics.toss_impact(season_start=season_start, season_end=season_end)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def home_away_summary(
    team: str, season_start: int | None = None, season_end: int | None = None
) -> pd.DataFrame:
    return metrics.home_away_summary(team, season_start, season_end)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def season_trend(team: str | None = None) -> pd.DataFrame:
    return metrics.season_trend(team)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def venue_summary(venue: str | None = None, min_matches: int = 0) -> pd.DataFrame:
    return metrics.venue_summary(venue, min_matches)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def venue_toss_impact(venue: str) -> pd.DataFrame:
    return metrics.venue_toss_impact(venue)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=8)
def hyderabad_summary() -> pd.DataFrame:
    return metrics.hyderabad_summary()


# ---------------------------------------------------------------------------
# Player views
# ---------------------------------------------------------------------------


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def batter_summary(
    player: str | None = None,
    season_start: int | None = None,
    season_end: int | None = None,
    min_balls: int = 0,
) -> pd.DataFrame:
    filters: dict[str, object] = {"season_start": season_start, "season_end": season_end}
    if player:
        filters["batter"] = player
    filters = {key: value for key, value in filters.items() if value is not None}
    return metrics.batter_summary(filters or None, min_balls=min_balls)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def bowler_summary(
    player: str | None = None,
    season_start: int | None = None,
    season_end: int | None = None,
    min_balls: int = 0,
) -> pd.DataFrame:
    filters: dict[str, object] = {"season_start": season_start, "season_end": season_end}
    if player:
        filters["bowler"] = player
    filters = {key: value for key, value in filters.items() if value is not None}
    return metrics.bowler_summary(filters or None, min_balls=min_balls)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def player_season_summary(player: str) -> pd.DataFrame:
    return metrics.player_season_summary(player)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=256)
def player_role(player: str) -> str:
    return preview.player_role(player)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=256)
def player_current_team(player: str) -> str:
    return metrics.player_current_team(player)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def phase_stats(
    player: str,
    role: str = "batter",
    season_start: int | None = None,
    season_end: int | None = None,
) -> pd.DataFrame:
    return metrics.phase_stats(player, role, season_start, season_end)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def team_phase_stats(
    team: str, season_start: int | None = None, season_end: int | None = None
) -> pd.DataFrame:
    return metrics.team_phase_stats(team, season_start, season_end)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def player_compare(player1: str, player2: str) -> pd.DataFrame:
    return metrics.player_compare(player1, player2)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def batter_vs_bowler(batter: str, bowler: str) -> pd.DataFrame:
    return metrics.batter_vs_bowler(batter, bowler)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=64)
def batter_vs_bowler_breakdown(
    batter: str, bowler: str, by: str = "season"
) -> pd.DataFrame:
    return metrics.batter_vs_bowler_breakdown(batter, bowler, by)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def team_venue_breakdown(team1: str, team2: str) -> pd.DataFrame:
    return preview.team_venue_breakdown(team1, team2)


# ---------------------------------------------------------------------------
# Match preview (cached because each card runs several aggregate queries)
# ---------------------------------------------------------------------------


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def likely_xi(team: str) -> dict[str, object]:
    return preview.likely_xi(team)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=32)
def team_preview(team1: str, team2: str, venue: str) -> dict[str, object]:
    return preview.team_preview(team1, team2, venue)


@st.cache_data(show_spinner=False, ttl=3600, max_entries=64)
def player_card(
    player: str,
    team: str,
    opponent: str,
    venue: str,
    opp_xi: Iterable[str] | None = None,
) -> dict[str, object]:
    return preview.player_card(
        player, team, opponent, venue, tuple(opp_xi) if opp_xi else None
    )


@st.cache_data(show_spinner=False, ttl=3600, max_entries=64)
def key_matchups(xi_a: Iterable[str], xi_b: Iterable[str]) -> pd.DataFrame:
    return preview.key_matchups(tuple(xi_a), tuple(xi_b))
