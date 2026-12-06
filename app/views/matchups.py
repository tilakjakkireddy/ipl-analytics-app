"""Matchups page: one batter versus one bowler lookup."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from app import components, data, theme
from app.sidebar import get_filters

BATTER_DEFAULT = "V Kohli"
BOWLER_DEFAULT = "YS Chahal"


def render() -> None:
    get_filters()
    theme.page_header(
        "🎯 Matchups",
        "Look up any batter-versus-bowler record in the database. Partial names work.",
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

    try:
        matchup = data.batter_vs_bowler(batter, bowler)
    except ValueError as error:
        components.friendly_empty(str(error))
        return
    if matchup.empty:
        components.friendly_empty(
            f"No ball-by-ball history for {batter} against {bowler}. "
            "They may never have faced each other."
        )
        return

    row = matchup.iloc[0]
    reliability = (
        "Reliable"
        if int(row["balls"]) >= 12
        else ("Limited" if int(row["balls"]) > 0 else "No data")
    )
    st.markdown(
        f"### {batter} vs {bowler} "
        f"{theme.reliability_badge(reliability)}",
        unsafe_allow_html=True,
    )
    theme.stat_grid(
        [
            {"label": "Balls", "value": components.int_fmt(row["balls"]), "sub": f"{int(row['deliveries'])} deliveries", "accent": "#2563EB"},
            {"label": "Runs", "value": components.int_fmt(row["runs"]), "sub": f"{int(row['boundaries'])} boundaries", "accent": "#E23744"},
            {"label": "Strike rate", "value": components.fmt(row["strike_rate"]), "sub": f"dot ball % {components.fmt(row['dot_ball_pct'], 1, '%')}", "accent": "#16A34A"},
            {"label": "Dismissals", "value": components.int_fmt(row["dismissals"]), "sub": "Bowler-credited dismissals", "accent": "#B42318"},
        ],
        columns=4,
    )

    fig = go.Figure(
        go.Bar(
            x=["Balls", "Runs", "Boundaries", "Dot balls", "Dismissals"],
            y=[
                int(row["balls"]),
                int(row["runs"]),
                int(row["boundaries"]),
                int(row["dot_balls"]),
                int(row["dismissals"]),
            ],
            marker_color=["#2563EB", "#E23744", "#F59E0B", "#64748B", "#16A34A"],
            text=[
                int(row["balls"]),
                int(row["runs"]),
                int(row["boundaries"]),
                int(row["dot_balls"]),
                int(row["dismissals"]),
            ],
            textposition="outside",
            cliponaxis=False,
        )
    )
    fig.update_layout(yaxis_title="Count", xaxis_title=None)
    theme.show_figure(fig, height=330)
    theme.insight(
        f"{batter} has scored {int(row['runs'])} off {int(row['balls'])} balls "
        f"(SR {row['strike_rate']:.2f}); {bowler} has dismissed him "
        f"{int(row['dismissals'])} time(s)."
    )

    st.dataframe(matchup, hide_index=True, use_container_width=True)
    components.download_csv(matchup, "matchup.csv", key="matchup_csv")

    theme.disclaimer(
        "Based on historical data. For learning and analysis only, not betting advice."
    )
