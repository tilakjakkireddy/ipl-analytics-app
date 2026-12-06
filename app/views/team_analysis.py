"""Team Analysis page: win rate, toss impact, home/away, and season trend."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import components, data, theme
from app.sidebar import get_filters

DEFAULT_TEAM = "Royal Challengers Bengaluru"


def _team_picker() -> str:
    teams = data.team_options(include_all=True)
    index = teams.index(DEFAULT_TEAM) if DEFAULT_TEAM in teams else 0
    return st.selectbox("Team", teams, index=index, key="team_analysis_team")


def _summary_cards(summary: pd.DataFrame, team: str) -> None:
    row = summary[summary["team"] == team]
    if row.empty:
        components.friendly_empty(
            "This team has no matches in the selected range and minimum-match filter."
        )
        return
    row = row.iloc[0]
    cards = [
        {
            "label": "Win %",
            "value": components.fmt(row["win_pct"], 1, "%"),
            "sub": f"{int(row['wins'])} wins / {int(row['decided_matches'])} decided",
            "accent": theme.team_color(team),
        },
        {
            "label": "Scheduled",
            "value": components.int_fmt(row["scheduled_matches"]),
            "sub": f"{int(row['no_results'])} no result · {int(row['super_over_matches'])} super over",
            "accent": "#2563EB",
        },
        {
            "label": "Losses",
            "value": components.int_fmt(row["losses"]),
            "sub": "No-result matches excluded from win %",
            "accent": "#B42318",
        },
    ]
    theme.stat_grid(cards, columns=3)


def _season_record(summary: pd.DataFrame, team: str) -> None:
    if summary.empty:
        components.friendly_empty("No team records for this range.")
        return
    ranked = summary.sort_values(["win_pct", "wins"], ascending=False).reset_index(drop=True)
    ranked.insert(0, "rank", range(1, len(ranked) + 1))
    st.dataframe(
        ranked[
            [
                "rank",
                "team",
                "scheduled_matches",
                "decided_matches",
                "wins",
                "losses",
                "no_results",
                "win_pct",
            ]
        ],
        hide_index=True,
        use_container_width=True,
    )
    components.download_csv(ranked, "team_win_rates.csv", key="team_win_csv")

    top = ranked.head(12).iloc[::-1]
    colors = [
        theme.team_color(name) if name == team else "#CBD5E1" for name in top["team"]
    ]
    fig = go.Figure(
        go.Bar(
            x=top["win_pct"],
            y=top["team"],
            orientation="h",
            marker_color=colors,
            text=[f"{value:.1f}%" for value in top["win_pct"]],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>Win %: %{x:.1f}<extra></extra>",
        )
    )
    fig.update_layout(xaxis=dict(title="Win %", range=[0, 105]), yaxis_title=None)
    theme.show_figure(fig, height=max(300, 28 * len(top)))
    leaders = ranked.head(1).iloc[0]
    selected = ranked[ranked["team"] == team]
    selected_text = (
        f"{team} is at {selected.iloc[0]['win_pct']:.1f}%"
        if not selected.empty
        else f"{team} is outside the qualifying table"
    )
    theme.insight(
        f"{leaders['team']} leads this range at {leaders['win_pct']:.1f}% "
        f"({int(leaders['wins'])} wins); {selected_text}."
    )


def _toss_tab(season_start: int, season_end: int) -> None:
    toss = data.toss_impact(season_start, season_end)
    if toss.empty:
        components.friendly_empty("No toss data for this range.")
        return
    st.dataframe(toss, hide_index=True, use_container_width=True)
    components.download_csv(toss, "toss_impact.csv", key="toss_csv")
    colors = ["#16A34A" if str(value) == "field" else "#2563EB" for value in toss["toss_decision"]]
    fig = go.Figure(
        go.Bar(
            x=toss["toss_decision"].str.title(),
            y=toss["toss_winner_win_pct"],
            marker_color=colors,
            text=[f"{value:.1f}%" for value in toss["toss_winner_win_pct"]],
            textposition="outside",
            cliponaxis=False,
        )
    )
    fig.update_layout(
        yaxis=dict(title="Toss winner win %", range=[0, 100]),
        xaxis_title=None,
    )
    theme.show_figure(fig, height=320)
    top = toss.sort_values("toss_winner_win_pct", ascending=False).iloc[0]
    theme.insight(
        f"Choosing to {top['toss_decision']} produced a "
        f"{top['toss_winner_win_pct']:.1f}% toss-winner win rate across "
        f"{int(top['decided_matches'])} decided matches."
    )


def _home_away_tab(team: str, season_start: int, season_end: int) -> None:
    split = data.home_away_summary(team, season_start, season_end)
    if split.empty:
        components.friendly_empty("No home/away split for this team and range.")
        return
    st.dataframe(split, hide_index=True, use_container_width=True)
    components.download_csv(split, "home_away.csv", key="home_away_csv")
    colors = ["#16A34A" if value == "Home" else "#64748B" for value in split["split"]]
    fig = go.Figure(
        go.Bar(
            x=split["split"],
            y=split["win_pct"],
            marker_color=colors,
            text=[
                f"{value:.1f}% ({int(wins)}/{int(matches)})"
                for value, wins, matches in zip(
                    split["win_pct"], split["wins"], split["decided_matches"]
                )
            ],
            textposition="outside",
            cliponaxis=False,
        )
    )
    fig.update_layout(
        yaxis=dict(title="Win %", range=[0, 100]),
        xaxis_title=None,
    )
    theme.show_figure(fig, height=320)
    home = split[split["split"] == "Home"]
    away = split[split["split"] != "Home"]
    home_text = (
        f"home {home.iloc[0]['win_pct']:.1f}%" if not home.empty else "no home sample"
    )
    away_text = (
        f"away/neutral {away.iloc[0]['win_pct']:.1f}%"
        if not away.empty
        else "no away sample"
    )
    theme.insight(f"{team}: {home_text} versus {away_text} in this range.")


def _season_trend_tab(team: str, season_start: int, season_end: int) -> None:
    trend = data.season_trend(team)
    trend = trend[
        (trend["season_year"] >= season_start) & (trend["season_year"] <= season_end)
    ]
    if trend.empty:
        components.friendly_empty("No season trend for this team and range.")
        return
    st.dataframe(trend, hide_index=True, use_container_width=True)
    components.download_csv(trend, "season_trend.csv", key="team_trend_csv")

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=trend["season_year"],
            y=trend["matches"],
            name="Matches",
            marker_color="#E4E7EC",
            yaxis="y2",
            hovertemplate="%{x}: %{y} matches<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=trend["season_year"],
            y=trend["run_rate"],
            name="Run rate",
            mode="lines+markers",
            line=dict(color=theme.team_color(team), width=3),
            marker=dict(size=7),
        )
    )
    fig.update_layout(
        yaxis=dict(title="Runs per over"),
        yaxis2=dict(title="Matches", overlaying="y", side="right", showgrid=False),
        hovermode="x unified",
    )
    theme.show_figure(fig, height=340)
    best = trend.loc[trend["run_rate"].idxmax()]
    first = trend.iloc[0]
    last = trend.iloc[-1]
    change = last["run_rate"] - first["run_rate"]
    theme.insight(
        f"Best scoring season: {int(best['season_year'])} at {best['run_rate']:.2f} "
        f"runs/over. From {int(first['season_year'])} to {int(last['season_year'])} "
        f"the change is {change:+.2f} runs/over."
    )


def render() -> None:
    filters = get_filters()
    theme.page_header(
        "📊 Team Analysis",
        "Win rates, toss impact, home advantage, and season-by-season scoring.",
    )
    team = _team_picker()
    summary = data.team_summary(
        season_start=filters["season_start"],
        season_end=filters["season_end"],
        min_matches=filters["min_matches"],
    )
    _summary_cards(summary, team)

    tabs = st.tabs(["Season record", "Toss impact", "Home vs away", "Season trend"])
    with tabs[0]:
        _season_record(summary, team)
    with tabs[1]:
        _toss_tab(filters["season_start"], filters["season_end"])
    with tabs[2]:
        _home_away_tab(team, filters["season_start"], filters["season_end"])
    with tabs[3]:
        _season_trend_tab(team, filters["season_start"], filters["season_end"])

    theme.disclaimer(
        "Based on historical data. For learning and analysis only, not betting advice."
    )
