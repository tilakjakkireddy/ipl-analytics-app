"""Venue Analysis page with venue stats and a Hyderabad quick-select."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from app import components, data, theme
from app.sidebar import get_filters

HYDERABAD_VENUE = "Rajiv Gandhi International Stadium"
DEFAULT_VENUE = "M Chinnaswamy Stadium"


def _venue_picker() -> str:
    options = data.venue_options()
    quick = st.toggle(
        "Hyderabad quick-select (SRH home)",
        value=False,
        key="hyderabad_quick_select",
        help="Jumps to the Rajiv Gandhi International Stadium.",
    )
    previous = st.session_state.get("_hyderabad_prev", False)
    if quick and not previous and HYDERABAD_VENUE in options:
        st.session_state["venue_choice"] = HYDERABAD_VENUE
    st.session_state["_hyderabad_prev"] = quick

    default = HYDERABAD_VENUE if quick and HYDERABAD_VENUE in options else DEFAULT_VENUE
    index = options.index(default) if default in options else 0
    return st.selectbox("Venue", options, index=index, key="venue_choice")


def _venue_cards(venue: str) -> None:
    summary = data.venue_summary(venue)
    if summary.empty:
        components.friendly_empty("No venue summary available.")
        return
    row = summary.iloc[0]
    cards = [
        {"label": "Matches", "value": components.int_fmt(row["matches"]), "sub": f"{row['city']}", "accent": "#2563EB"},
        {"label": "Avg 1st innings", "value": components.fmt(row["avg_first_innings"], 1), "sub": f"2nd {components.fmt(row['avg_second_innings'], 1)}", "accent": "#E23744"},
        {"label": "Highest 1st innings", "value": components.int_fmt(row["highest_first_innings"]), "sub": f"lowest {int(row['lowest_first_innings'])}", "accent": "#F59E0B"},
        {"label": "Chase win %", "value": components.fmt(row["chase_win_pct"], 1, "%"), "sub": f"{int(row['chases'])} chases", "accent": "#16A34A"},
    ]
    theme.stat_grid(cards, columns=4)

    if venue == HYDERABAD_VENUE:
        hyd = data.hyderabad_summary()
        if not hyd.empty:
            srh = hyd.iloc[0]
            st.markdown("#### Hyderabad snapshot · Sunrisers Hyderabad")
            theme.stat_grid(
                [
                    {"label": "SRH matches", "value": components.int_fmt(srh.get("srh_matches")), "sub": "At this ground", "accent": "#F26522"},
                    {"label": "SRH wins", "value": components.int_fmt(srh.get("srh_wins")), "sub": "Decided matches", "accent": "#F26522"},
                    {"label": "SRH win %", "value": components.fmt(srh.get("srh_win_pct"), 1, "%"), "sub": "At this ground", "accent": "#F26522"},
                ],
                columns=3,
            )


def _scoring_chart(venue: str, min_matches: int) -> None:
    frame = data.venue_summary(min_matches=min_matches)
    if frame.empty:
        components.friendly_empty("No venues pass the minimum-match filter.")
        return
    top = frame.sort_values("avg_first_innings", ascending=False).head(12).iloc[::-1]
    colors = [
        "#E23744" if name == venue else "#CBD5E1" for name in top["venue"]
    ]
    fig = go.Figure(
        go.Bar(
            x=top["avg_first_innings"],
            y=top["venue"],
            orientation="h",
            marker_color=colors,
            text=[f"{value:.1f}" for value in top["avg_first_innings"]],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>Average first innings: %{x:.1f}<extra></extra>",
        )
    )
    fig.update_layout(
        xaxis=dict(title="Average first-innings score"),
        yaxis_title=None,
    )
    theme.show_figure(fig, height=max(320, 27 * len(top)))
    leaders = frame.sort_values("avg_first_innings", ascending=False).head(1).iloc[0]
    selected = frame[frame["venue"] == venue]
    selected_text = (
        f"{venue} averages {selected.iloc[0]['avg_first_innings']:.1f}"
        if not selected.empty
        else f"{venue} is outside the qualifying venues"
    )
    theme.insight(
        f"{leaders['venue']} has the highest first-innings average at "
        f"{leaders['avg_first_innings']:.1f}; {selected_text}."
    )
    components.download_csv(frame, "venue_scoring.csv", key="venue_scoring_csv")


def _chase_chart(venue: str, min_matches: int) -> None:
    frame = data.venue_summary(min_matches=min_matches)
    frame = frame.dropna(subset=["chase_win_pct"])
    if frame.empty:
        components.friendly_empty("No chase data for the current filter.")
        return
    top = frame.sort_values("chase_win_pct", ascending=False).head(12).iloc[::-1]
    colors = [
        "#16A34A" if name == venue else "#CBD5E1" for name in top["venue"]
    ]
    fig = go.Figure(
        go.Bar(
            x=top["chase_win_pct"],
            y=top["venue"],
            orientation="h",
            marker_color=colors,
            text=[f"{value:.1f}%" for value in top["chase_win_pct"]],
            textposition="outside",
            cliponaxis=False,
        )
    )
    fig.update_layout(
        xaxis=dict(title="Chase win %", range=[0, 105]),
        yaxis_title=None,
    )
    theme.show_figure(fig, height=max(320, 27 * len(top)))
    best = frame.sort_values("chase_win_pct", ascending=False).iloc[0]
    theme.insight(
        f"{best['venue']} has the best chase win rate at "
        f"{best['chase_win_pct']:.1f}% across {int(best['chases'])} chases."
    )


def _toss_chart(venue: str) -> None:
    toss = data.venue_toss_impact(venue)
    if toss.empty:
        components.friendly_empty("No decided toss data at this venue.")
        return
    st.dataframe(toss, hide_index=True, use_container_width=True)
    components.download_csv(toss, "venue_toss_impact.csv", key="venue_toss_csv")
    colors = ["#16A34A" if value == "field" else "#2563EB" for value in toss["toss_decision"]]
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
        f"At this venue, choosing to {top['toss_decision']} after winning the toss "
        f"has a {top['toss_winner_win_pct']:.1f}% toss-winner win rate."
    )


def render() -> None:
    filters = get_filters()
    theme.page_header(
        "🏟️ Venue Analysis",
        "Scoring, chase rates, toss trends, and a one-click Hyderabad view.",
    )
    venue = _venue_picker()
    _venue_cards(venue)

    tabs = st.tabs(["Scoring", "Chases", "Toss trend"])
    with tabs[0]:
        _scoring_chart(venue, filters["min_matches"])
    with tabs[1]:
        _chase_chart(venue, filters["min_matches"])
    with tabs[2]:
        _toss_chart(venue)

    theme.disclaimer(
        "Based on historical data. For learning and analysis only, not betting advice."
    )
