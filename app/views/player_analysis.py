"""Player Analysis page with partial-name search and batting/bowling views."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import components, data, theme
from app.sidebar import get_filters

DEFAULT_PLAYER = "V Kohli"


def _batting_overview(
    player: str, start: int, end: int, accent: str, min_balls: int
) -> None:
    frame = data.batter_summary(player, start, end, min_balls=min_balls)
    if frame.empty:
        components.friendly_empty(
            f"No batting record for {data.display_name(player)} in the selected "
            f"season range with at least {min_balls} balls."
        )
        return
    row = frame.iloc[0]
    theme.stat_grid(
        [
            {"label": "Runs", "value": components.int_fmt(row["runs"]), "sub": f"{int(row['innings'])} innings", "accent": accent},
            {"label": "Strike rate", "value": components.fmt(row["strike_rate"]), "sub": f"{int(row['balls_faced'])} balls", "accent": accent},
            {"label": "Average", "value": components.fmt(row["batting_average"]), "sub": f"{int(row['dismissals'])} dismissals", "accent": accent},
            {"label": "Boundaries", "value": components.int_fmt(row["boundaries"]), "sub": f"{int(row['sixes'])} sixes", "accent": accent},
        ],
        columns=4,
    )
    display = frame[
        [
            "batter",
            "matches",
            "innings",
            "runs",
            "balls_faced",
            "dismissals",
            "strike_rate",
            "batting_average",
            "boundary_pct",
            "dot_ball_pct",
        ]
    ].copy()
    display = components.display_frame(display, columns=("batter",))
    st.dataframe(display, hide_index=True, use_container_width=True)
    components.download_csv(display, "player_batting.csv", key="player_batting_csv")

    trend = data.player_season_summary(player)
    trend = trend[
        (trend["season_year"] >= start) & (trend["season_year"] <= end)
    ]
    if not trend.empty:
        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=trend["season_year"],
                y=trend["runs"],
                name="Runs",
                marker_color=accent,
                text=trend["runs"],
                textposition="outside",
                cliponaxis=False,
            )
        )
        fig.add_trace(
            go.Scatter(
                x=trend["season_year"],
                y=trend["strike_rate"],
                name="Strike rate",
                mode="lines+markers",
                line=dict(color="#111827", width=2),
                marker=dict(size=6),
                yaxis="y2",
            )
        )
        fig.update_layout(
            yaxis=dict(title="Runs"),
            yaxis2=dict(title="SR", overlaying="y", side="right", showgrid=False),
            hovermode="x unified",
        )
        theme.show_figure(fig, height=340)
        best = trend.loc[trend["runs"].idxmax()]
        theme.insight(
            f"{data.display_name(player)} scored {int(trend['runs'].sum()):,} runs "
            f"in this range; the best season was {int(best['season_year'])} with "
            f"{int(best['runs'])} runs at SR {best['strike_rate']:.2f}."
        )
        components.download_csv(trend, "player_batting_by_season.csv", key="player_bat_season_csv")


def _bowling_overview(
    player: str, start: int, end: int, accent: str, min_balls: int
) -> None:
    frame = data.bowler_summary(player, start, end, min_balls=min_balls)
    if frame.empty:
        components.friendly_empty(
            f"No bowling record for {data.display_name(player)} in the selected "
            f"season range with at least {min_balls} legal balls."
        )
        return
    row = frame.iloc[0]
    theme.stat_grid(
        [
            {"label": "Wickets", "value": components.int_fmt(row["wickets"]), "sub": f"{int(row['innings'])} innings", "accent": accent},
            {"label": "Economy", "value": components.fmt(row["economy"]), "sub": f"{int(row['legal_balls'])} legal balls", "accent": accent},
            {"label": "Average", "value": components.fmt(row["bowling_average"]), "sub": f"SR {components.fmt(row['bowling_strike_rate'])}", "accent": accent},
            {"label": "Dot ball %", "value": components.fmt(row["dot_ball_pct"], 1, "%"), "sub": f"{int(row['dot_balls'])} dot balls", "accent": accent},
        ],
        columns=4,
    )
    display = frame[
        [
            "bowler",
            "matches",
            "innings",
            "legal_balls",
            "runs_conceded",
            "wickets",
            "economy",
            "bowling_average",
            "bowling_strike_rate",
            "dot_ball_pct",
        ]
    ].copy()
    display = components.display_frame(display, columns=("bowler",))
    st.dataframe(display, hide_index=True, use_container_width=True)
    components.download_csv(display, "player_bowling.csv", key="player_bowling_csv")

    trend = data.player_season_summary(player)
    trend = trend[
        (trend["season_year"] >= start) & (trend["season_year"] <= end)
    ]
    if not trend.empty:
        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=trend["season_year"],
                y=trend["wickets"],
                name="Wickets",
                marker_color=accent,
                text=trend["wickets"],
                textposition="outside",
                cliponaxis=False,
            )
        )
        fig.add_trace(
            go.Scatter(
                x=trend["season_year"],
                y=trend["economy"],
                name="Economy",
                mode="lines+markers",
                line=dict(color="#111827", width=2),
                marker=dict(size=6),
                yaxis="y2",
            )
        )
        fig.update_layout(
            yaxis=dict(title="Wickets"),
            yaxis2=dict(title="Economy", overlaying="y", side="right", showgrid=False),
            hovermode="x unified",
        )
        theme.show_figure(fig, height=340)
        best = trend.loc[trend["wickets"].idxmax()]
        theme.insight(
            f"{data.display_name(player)} took {int(trend['wickets'].sum()):,} "
            f"wickets in this range; the best season was "
            f"{int(best['season_year'])} with {int(best['wickets'])} wickets."
        )
        components.download_csv(trend, "player_bowling_by_season.csv", key="player_bowl_season_csv")


def _batting_phases(player: str, start: int, end: int, accent: str) -> None:
    phase = data.phase_stats(player, "batter", start, end)
    if phase.empty or int(phase["balls_faced"].sum()) == 0:
        components.friendly_empty("No batting phase data in this range.")
        return
    fig = go.Figure(
        go.Bar(
            x=phase["phase"].str.title(),
            y=phase["strike_rate"],
            marker_color=accent,
            text=[
                f"{value:.1f} ({int(balls)} balls)"
                for value, balls in zip(phase["strike_rate"], phase["balls_faced"])
            ],
            textposition="outside",
            cliponaxis=False,
        )
    )
    fig.update_layout(
        yaxis=dict(title="Strike rate", range=[0, max(160, phase["strike_rate"].max() * 1.25)]),
        xaxis_title=None,
    )
    theme.show_figure(fig, height=320)
    st.dataframe(phase, hide_index=True, use_container_width=True)
    components.download_csv(phase, "player_batting_phases.csv", key="player_bat_phase_csv")
    best = phase.loc[phase["strike_rate"].idxmax()]
    theme.insight(
        f"Best batting phase: {best['phase'].title()} at "
        f"SR {best['strike_rate']:.2f} from {int(best['balls_faced'])} balls."
    )


def _bowling_phases(player: str, start: int, end: int, accent: str) -> None:
    phase = data.phase_stats(player, "bowler", start, end)
    if phase.empty or int(phase["legal_balls"].sum()) == 0:
        components.friendly_empty("No bowling phase data in this range.")
        return
    fig = go.Figure(
        go.Bar(
            x=phase["phase"].str.title(),
            y=phase["economy"],
            marker_color=accent,
            text=[
                f"{value:.2f} ({int(balls)} balls)"
                for value, balls in zip(phase["economy"], phase["legal_balls"])
            ],
            textposition="outside",
            cliponaxis=False,
        )
    )
    fig.update_layout(
        yaxis=dict(title="Economy"),
        xaxis_title=None,
    )
    theme.show_figure(fig, height=320)
    st.dataframe(phase, hide_index=True, use_container_width=True)
    components.download_csv(phase, "player_bowling_phases.csv", key="player_bowl_phase_csv")
    best = phase.loc[phase["economy"].idxmin()]
    theme.insight(
        f"Best bowling phase: {best['phase'].title()} at economy "
        f"{best['economy']:.2f} from {int(best['legal_balls'])} legal balls."
    )


def render() -> None:
    filters = get_filters()
    theme.page_header(
        "🏃 Player Analysis",
        "Search any Cricsheet player by part of their name, then switch between batting and bowling.",
    )
    player = components.searchable_player(
        "Player", "player_analysis", default=DEFAULT_PLAYER
    )
    if player is None:
        return

    components.player_hero(
        player,
        data.player_current_team(player) or "IPL",
        data.player_role(player),
        subtitle="Career identity · photo and full name from Wikidata",
    )

    view = st.radio(
        "View",
        ["Batting", "Bowling"],
        horizontal=True,
        key="player_analysis_view",
    )
    accent = "#E23744" if view == "Batting" else "#2563EB"
    start, end = filters["season_start"], filters["season_end"]

    tabs = st.tabs(["Summary", "Season trend", "Phase profile"])
    with tabs[0]:
        if view == "Batting":
            _batting_overview(player, start, end, accent, filters["min_balls"])
        else:
            _bowling_overview(player, start, end, accent, filters["min_balls"])
    with tabs[1]:
        if view == "Batting":
            trend = data.player_season_summary(player)
            trend = trend[(trend["season_year"] >= start) & (trend["season_year"] <= end)]
            if trend.empty:
                components.friendly_empty("No season rows in this range.")
            else:
                st.dataframe(trend, hide_index=True, use_container_width=True)
                components.download_csv(trend, "player_season_trend.csv", key="player_season_csv")
        else:
            trend = data.player_season_summary(player)
            trend = trend[(trend["season_year"] >= start) & (trend["season_year"] <= end)]
            if trend.empty:
                components.friendly_empty("No season rows in this range.")
            else:
                st.dataframe(trend, hide_index=True, use_container_width=True)
                components.download_csv(trend, "player_season_trend.csv", key="player_season_csv_bowl")
    with tabs[2]:
        if view == "Batting":
            _batting_phases(player, start, end, accent)
        else:
            _bowling_phases(player, start, end, accent)

    theme.disclaimer(
        "Based on historical data. For learning and analysis only, not betting advice."
    )
