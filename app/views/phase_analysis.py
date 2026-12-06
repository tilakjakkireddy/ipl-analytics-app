"""Phase Analysis page: powerplay, middle, and death for a player or team."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from app import components, data, theme
from app.sidebar import get_filters

DEFAULT_PLAYER = "V Kohli"
DEFAULT_TEAM = "Royal Challengers Bengaluru"


def _player_phase(player: str, role: str, start: int, end: int) -> None:
    phase = data.phase_stats(player, role, start, end)
    if phase.empty:
        components.friendly_empty("No phase rows for this player.")
        return

    if role == "batter":
        if int(phase["balls_faced"].sum()) == 0:
            components.friendly_empty("No batting phase sample in this range.")
            return
        fig = go.Figure(
            go.Bar(
                x=phase["phase"].str.title(),
                y=phase["strike_rate"],
                marker_color=["#2563EB", "#7C3AED", "#E23744"],
                text=[
                    f"{value:.1f}<br>{int(balls)} balls"
                    for value, balls in zip(phase["strike_rate"], phase["balls_faced"])
                ],
                textposition="outside",
                cliponaxis=False,
            )
        )
        fig.update_layout(
            yaxis=dict(
                title="Strike rate",
                range=[0, max(160, phase["strike_rate"].max() * 1.25)],
            ),
            xaxis_title=None,
        )
        theme.show_figure(fig, height=330)
        best = phase.loc[phase["strike_rate"].idxmax()]
        theme.insight(
            f"{data.display_name(player)} scores fastest in the "
            f"{best['phase']} at SR {best['strike_rate']:.2f} from "
            f"{int(best['balls_faced'])} balls."
        )
    else:
        if int(phase["legal_balls"].sum()) == 0:
            components.friendly_empty("No bowling phase sample in this range.")
            return
        fig = go.Figure(
            go.Bar(
                x=phase["phase"].str.title(),
                y=phase["economy"],
                marker_color=["#2563EB", "#7C3AED", "#E23744"],
                text=[
                    f"{value:.2f}<br>{int(balls)} balls"
                    for value, balls in zip(phase["economy"], phase["legal_balls"])
                ],
                textposition="outside",
                cliponaxis=False,
            )
        )
        fig.update_layout(yaxis_title="Economy", xaxis_title=None)
        theme.show_figure(fig, height=330)
        best = phase.loc[phase["economy"].idxmin()]
        theme.insight(
            f"{data.display_name(player)} is most economical in the "
            f"{best['phase']} at {best['economy']:.2f} from "
            f"{int(best['legal_balls'])} legal balls."
        )

    st.dataframe(phase, hide_index=True, use_container_width=True)
    components.download_csv(
        phase, f"phase_{player.replace(' ', '_').lower()}.csv", key="phase_player_csv"
    )


def _team_phase(team: str, start: int, end: int) -> None:
    phase = data.team_phase_stats(team, start, end)
    if phase.empty:
        components.friendly_empty("No team phase rows in this range.")
        return
    st.dataframe(phase, hide_index=True, use_container_width=True)
    components.download_csv(phase, "team_phases.csv", key="phase_team_csv")

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=phase["phase"].str.title(),
            y=phase["batting_strike_rate"],
            name="Batting SR",
            marker_color=theme.team_color(team),
            text=[f"{value:.1f}" for value in phase["batting_strike_rate"]],
            textposition="outside",
            cliponaxis=False,
        )
    )
    fig.add_trace(
        go.Scatter(
            x=phase["phase"].str.title(),
            y=phase["bowling_economy"],
            name="Bowling economy",
            mode="lines+markers",
            line=dict(color="#111827", width=2),
            marker=dict(size=8),
            yaxis="y2",
        )
    )
    fig.update_layout(
        yaxis=dict(title="Batting strike rate"),
        yaxis2=dict(
            title="Bowling economy",
            overlaying="y",
            side="right",
            showgrid=False,
        ),
        xaxis_title=None,
    )
    theme.show_figure(fig, height=350)

    best_bat = phase.loc[phase["batting_strike_rate"].idxmax()]
    best_bowl = phase.loc[phase["bowling_economy"].idxmin()]
    theme.insight(
        f"{team} bats fastest in the {best_bat['phase']} "
        f"(SR {best_bat['batting_strike_rate']:.2f}) and bowls best in the "
        f"{best_bowl['phase']} (economy {best_bowl['bowling_economy']:.2f})."
    )


def render() -> None:
    filters = get_filters()
    theme.page_header(
        "⏱️ Phase Analysis",
        "Powerplay (1-6), middle (7-15), and death (16-20) splits for a player or team.",
    )
    mode = st.radio(
        "Analyse",
        ["Player", "Team"],
        horizontal=True,
        key="phase_mode",
    )

    if mode == "Player":
        player = components.searchable_player(
            "Player", "phase_player", default=DEFAULT_PLAYER
        )
        role = st.radio(
            "Phase view",
            ["Batter", "Bowler"],
            horizontal=True,
            key="phase_role",
        )
        if player:
            components.player_hero(
                player,
                data.player_current_team(player) or "IPL",
                data.player_role(player),
            )
            _player_phase(
                player,
                role.lower(),
                filters["season_start"],
                filters["season_end"],
            )
    else:
        teams = data.team_options(include_all=True)
        index = teams.index(DEFAULT_TEAM) if DEFAULT_TEAM in teams else 0
        team = st.selectbox("Team", teams, index=index, key="phase_team")
        _team_phase(team, filters["season_start"], filters["season_end"])

    theme.disclaimer(
        "Based on historical data. For learning and analysis only, not betting advice."
    )
