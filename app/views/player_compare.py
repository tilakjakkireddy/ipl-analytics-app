"""Player Compare page: two players side by side with radar profiles."""

from __future__ import annotations

import math
from typing import Iterable

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import components, data, theme
from app.sidebar import get_filters

PLAYER1_DEFAULT = "V Kohli"
PLAYER2_DEFAULT = "RG Sharma"

BATTING_METRICS = [
    ("runs", "Runs", False),
    ("strike_rate", "Strike rate", False),
    ("batting_average", "Average", False),
    ("boundary_pct", "Boundary %", False),
    ("sixes", "Sixes", False),
]
BOWLING_METRICS = [
    ("wickets", "Wickets", False),
    ("dot_ball_pct", "Dot ball %", False),
    ("economy", "Economy", True),
    ("bowling_average", "Average", True),
    ("bowling_strike_rate", "Strike rate", True),
]


def _row_for(compare: pd.DataFrame, player: str, role: str) -> pd.Series | None:
    subset = compare[(compare["player"] == player) & (compare["role"] == role)]
    return None if subset.empty else subset.iloc[0]


def _values(row: pd.Series | None, metrics: Iterable[tuple[str, str, bool]]) -> list[float | None]:
    if row is None:
        return [None for _ in metrics]
    values: list[float | None] = []
    for key, _label, _lower_better in metrics:
        value = row.get(key)
        if value is None or (isinstance(value, float) and math.isnan(value)):
            values.append(None)
        else:
            values.append(float(value))
    return values


def _normalise(values: list[float | None], lower_better: bool) -> list[float]:
    present = [value for value in values if value is not None and value > 0]
    if not present:
        return [0.0 for _ in values]
    if lower_better:
        best = min(present)
        return [
            0.0 if value is None or value <= 0 else min(100.0, best / value * 100.0)
            for value in values
        ]
    best = max(present)
    return [
        0.0 if value is None else min(100.0, value / best * 100.0)
        for value in values
    ]


def _radar(
    compare: pd.DataFrame,
    player1: str,
    player2: str,
    role: str,
    metrics: list[tuple[str, str, bool]],
) -> None:
    row1 = _row_for(compare, player1, role)
    row2 = _row_for(compare, player2, role)
    if row1 is None or row2 is None:
        components.friendly_empty(
            f"Both players need a {role} record for this radar. "
            "Try a different player or the other tab."
        )
        return

    raw1 = _values(row1, metrics)
    raw2 = _values(row2, metrics)
    categories = [label for _key, label, _lower in metrics]
    fig = go.Figure()
    for player, raw, color in (
        (player1, raw1, theme.CHART_COLORS[0]),
        (player2, raw2, theme.CHART_COLORS[1]),
    ):
        label = data.display_name(player)
        scores = []
        custom = []
        for index, (_key, _label, lower) in enumerate(metrics):
            pair = [raw1[index], raw2[index]]
            scores.append(_normalise(pair, lower)[0 if player == player1 else 1])
            custom.append("—" if raw[index] is None else f"{raw[index]:.2f}")
        fig.add_trace(
            go.Scatterpolar(
                r=scores + [scores[0]],
                theta=categories + [categories[0]],
                name=label,
                line=dict(color=color, width=2),
                fill="toself",
                customdata=custom + [custom[0]],
                hovertemplate="%{theta}: %{customdata}<extra>" + label + "</extra>",
            )
        )
    fig.update_layout(
        polar=dict(radialaxis=dict(visible=True, range=[0, 100], showticklabels=False)),
        showlegend=True,
        margin=dict(l=20, r=20, t=20, b=20),
    )
    theme.show_figure(fig, height=390)

    if role == "batter":
        lead = row1["runs"] >= row2["runs"]
        leader = data.display_name(player1 if lead else player2)
        theme.insight(
            f"{leader} leads the batting comparison on runs "
            f"({int(max(row1['runs'], row2['runs'])):,} vs "
            f"{int(min(row1['runs'], row2['runs'])):,}); "
            "the radar normalises each shape to 100 for the stronger value."
        )
    else:
        leader = data.display_name(player1 if row1["wickets"] >= row2["wickets"] else player2)
        theme.insight(
            f"{leader} leads on wickets "
            f"({int(max(row1['wickets'], row2['wickets'])):,} vs "
            f"{int(min(row1['wickets'], row2['wickets'])):,}); "
            "economy and average are inverted so a bigger radar point is better."
        )


def render() -> None:
    get_filters()
    theme.page_header(
        "⚖️ Player Compare",
        "Two careers side by side. The radar normalises each metric so the shapes are comparable.",
    )
    left, right = st.columns(2)
    with left:
        player1 = components.searchable_player(
            "Player 1", "compare_p1", default=PLAYER1_DEFAULT
        )
    with right:
        player2 = components.searchable_player(
            "Player 2", "compare_p2", default=PLAYER2_DEFAULT
        )
    if player1 is None or player2 is None:
        return
    if player1 == player2:
        st.warning("Pick two different players to compare.")
        return

    compare = data.player_compare(player1, player2)
    if compare.empty:
        components.friendly_empty("No comparable records for these players.")
        return

    st.caption(
        "This page uses career totals so both samples are complete. "
        "Use Player Analysis for a season-range view."
    )
    hero_left, hero_right = st.columns(2)
    with hero_left:
        components.player_hero(
            player1,
            data.player_current_team(player1) or "IPL",
            data.player_role(player1),
        )
    with hero_right:
        components.player_hero(
            player2,
            data.player_current_team(player2) or "IPL",
            data.player_role(player2),
        )
    display = compare[
        [
            "player",
            "role",
            "matches",
            "runs",
            "strike_rate",
            "batting_average",
            "wickets",
            "economy",
            "bowling_average",
            "dot_ball_pct",
        ]
    ].copy()
    display = components.display_frame(display, columns=("player",))
    st.dataframe(display, hide_index=True, use_container_width=True)
    components.download_csv(display, "player_compare.csv", key="compare_csv")

    tabs = st.tabs(["Batting radar", "Bowling radar"])
    with tabs[0]:
        _radar(compare, player1, player2, "batter", BATTING_METRICS)
    with tabs[1]:
        _radar(compare, player1, player2, "bowler", BOWLING_METRICS)

    theme.disclaimer(
        "Based on historical data. For learning and analysis only, not betting advice."
    )
