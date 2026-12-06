"""Matchups page: a full batter-versus-bowler dashboard."""

from __future__ import annotations

import streamlit as st

from app import components, data, theme
from app.sidebar import get_filters

BATTER_DEFAULT = "V Kohli"
BOWLER_DEFAULT = "YS Chahal"


def _player_team(player: str) -> str:
    """Return a player's most recent team, or a neutral label."""
    return data.player_current_team(player) or "IPL"


@st.fragment
def _dashboard(batter: str, bowler: str) -> None:
    """Render the dashboard in a fragment so its own controls stay local."""
    components.render_matchup_dashboard(
        batter,
        bowler,
        _player_team(batter),
        _player_team(bowler),
    )
    theme.disclaimer(
        "Career head-to-head from ball-by-ball data. Reliability is based on "
        "balls faced in this matchup; low samples are labelled, never hidden."
    )


def render() -> None:
    get_filters()
    theme.page_header(
        "🎯 Matchups",
        "Pick any batter and bowler. Full names are shown, partial search works, "
        "and every number comes from the ball-by-ball record.",
    )

    left, right = st.columns(2)
    with left:
        batter = components.searchable_player(
            "Batter", "matchup_batter", default=BATTER_DEFAULT
        )
    with right:
        bowler = components.searchable_player(
            "Bowler", "matchup_bowler", default=BOWLER_DEFAULT
        )
    if batter is None or bowler is None:
        return
    if batter == bowler:
        components.friendly_empty(
            "Pick two different players: one batting, one bowling.", "🙃"
        )
        return

    with st.spinner("Loading the matchup dashboard…"):
        _dashboard(batter, bowler)
