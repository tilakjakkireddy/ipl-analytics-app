"""Global sidebar filters shared by every page."""

from __future__ import annotations

import streamlit as st

from app import data


def render_sidebar_filters() -> dict[str, int]:
    """Render season-range and minimum-sample filters in the sidebar.

    Values are stored in ``st.session_state['filters']`` so each page can read
    the same range without duplicating widget code.
    """
    options = data.season_options()
    first, last = min(options), max(options)

    with st.sidebar:
        st.markdown("### 🎛️ Filters")
        if len(options) > 1:
            selected = st.select_slider(
                "Season range",
                options=options,
                value=(first, last),
                key="global_season_range",
                help="Used by team, player, phase, and venue tables where a season split exists.",
            )
            season_start, season_end = int(selected[0]), int(selected[1])
        else:
            season_start = season_end = int(first)
            st.caption(f"Only one season available: {first}")

        min_balls = st.number_input(
            "Minimum balls",
            min_value=0,
            max_value=10_000,
            value=0,
            step=60,
            help="Player tables hide samples below this many balls.",
            key="global_min_balls",
        )
        min_matches = st.number_input(
            "Minimum matches",
            min_value=0,
            max_value=500,
            value=0,
            step=5,
            help="Team and venue tables hide samples below this many matches.",
            key="global_min_matches",
        )

        st.divider()
        freshness = data.data_freshness()
        st.caption(
            f"Database: {freshness['matches']:,} matches · "
            f"{freshness['deliveries']:,} deliveries"
        )
        st.caption(
            f"Latest match: {freshness['last_match']} · "
            f"season {freshness['latest_season']}"
        )

    filters = {
        "season_start": season_start,
        "season_end": season_end,
        "min_balls": int(min_balls),
        "min_matches": int(min_matches),
    }
    st.session_state["filters"] = filters
    return filters


def get_filters() -> dict[str, int]:
    """Read the current sidebar filters, with safe defaults."""
    if "filters" in st.session_state:
        return st.session_state["filters"]
    first, last = data.season_bounds()
    return {
        "season_start": first,
        "season_end": last,
        "min_balls": 0,
        "min_matches": 0,
    }
