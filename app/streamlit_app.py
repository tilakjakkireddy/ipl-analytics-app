"""Entrypoint for the IPL analytics app.

Run locally with:
    streamlit run app/streamlit_app.py

The app is read-only: every number comes from ``data/app/ipl_app.db`` through
``src.metrics`` and ``src.preview``.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Streamlit runs this file as a script, so make the repository importable.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

st.set_page_config(
    page_title="IPL Analytics",
    page_icon="🏏",
    layout="wide",
    initial_sidebar_state="expanded",
)

from app import theme  # noqa: E402
from app.sidebar import render_sidebar_filters  # noqa: E402
from app.views import (  # noqa: E402
    about,
    match_preview,
    matchups,
    phase_analysis,
    player_analysis,
    player_compare,
    team_analysis,
    venue_analysis,
    win_predictor,
)

theme.inject_theme()

PAGES = [
    st.Page(
        match_preview.render,
        title="Match Preview",
        icon="🏏",
        url_path="match-preview",
        default=True,
    ),
    st.Page(
        win_predictor.render,
        title="Win Predictor",
        icon="📈",
        url_path="win-predictor",
    ),
    st.Page(
        team_analysis.render,
        title="Team Analysis",
        icon="📊",
        url_path="team-analysis",
    ),
    st.Page(
        player_analysis.render,
        title="Player Analysis",
        icon="🏃",
        url_path="player-analysis",
    ),
    st.Page(
        player_compare.render,
        title="Player Compare",
        icon="⚖️",
        url_path="player-compare",
    ),
    st.Page(matchups.render, title="Matchups", icon="🎯", url_path="matchups"),
    st.Page(
        venue_analysis.render,
        title="Venue Analysis",
        icon="🏟️",
        url_path="venue-analysis",
    ),
    st.Page(
        phase_analysis.render,
        title="Phase Analysis",
        icon="⏱️",
        url_path="phase-analysis",
    ),
    st.Page(about.render, title="About / Methodology", icon="📘", url_path="about"),
]

page = st.navigation(PAGES, position="sidebar", expanded=True)
render_sidebar_filters()
page.run()
