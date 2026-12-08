"""Home page: data-driven match preview for two teams at one venue."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import components, data, theme
from app.sidebar import get_filters
from src import model_data, preview
from src.config import ALL_STADIUMS_LABEL

TEAM1_DEFAULT = "Royal Challengers Bengaluru"
TEAM2_DEFAULT = "Sunrisers Hyderabad"
VENUE_DEFAULT = ALL_STADIUMS_LABEL


def _default_index(options: list[str], value: str) -> int:
    return options.index(value) if value in options else 0


def _team_controls() -> tuple[str, str, str]:
    """Render the team and venue controls and return a valid matchup."""
    include_all = st.checkbox(
        "Show all historic teams",
        value=False,
        help="Active teams are the ten franchises from the latest season.",
    )
    teams = data.team_options(include_all)
    venues = data.venue_options(include_all_stadiums=True)

    left, middle, right = st.columns([1.1, 1.1, 1.5])
    with left:
        team1 = st.selectbox(
            "Team 1",
            teams,
            index=_default_index(teams, TEAM1_DEFAULT),
            key="preview_team1",
        )
    with middle:
        team2 = st.selectbox(
            "Team 2",
            teams,
            index=_default_index(teams, TEAM2_DEFAULT),
            key="preview_team2",
        )
    with right:
        venue = st.selectbox(
            "Venue",
            venues,
            index=_default_index(venues, VENUE_DEFAULT),
            key="preview_venue",
        )

    if team1 == team2:
        fallback = next((name for name in teams if name != team1), None)
        if fallback:
            st.warning(f"Choose two different teams. Showing {fallback} as Team 2.")
            team2 = fallback
    return team1, team2, venue


def _h2h_counts(block: dict[str, object] | None) -> dict[str, int]:
    """Return the head-to-head counts from a preview block, safely."""
    summary = (block or {}).get("summary", {}) if isinstance(block, dict) else {}
    return {
        "matches": int(summary.get("matches") or 0),
        "wins1": int(summary.get("wins_team1") or 0),
        "wins2": int(summary.get("wins_team2") or 0),
        "ties": int(summary.get("ties") or 0),
        "super_over": int(summary.get("super_over") or 0),
        "no_results": int(summary.get("no_results") or 0),
    }


def _h2h_sub(counts: dict[str, int], label: str) -> str:
    """Build a compact head-to-head sub-line that never hides ties."""
    parts = [f"{counts['matches']} matches"]
    if counts["super_over"]:
        parts.append(f"{counts['super_over']} super over")
    if counts["ties"]:
        parts.append(f"{counts['ties']} tie")
    if counts["no_results"]:
        parts.append(f"{counts['no_results']} no result")
    return f"{label} · " + " · ".join(parts)


def _render_recent_form(result: dict[str, object], team1: str, team2: str) -> None:
    """Render recent form, clearly labelled as overall rather than at-venue."""
    st.markdown("#### Recent form")
    st.caption("Overall · last 5 matches across all venues (not venue-specific)")
    form = result.get("recent_form", {})
    col1, col2 = st.columns(2)
    with col1:
        components.recent_form_block(
            team1, form.get(team1, pd.DataFrame()), theme.team_color(team1)
        )
    with col2:
        components.recent_form_block(
            team2, form.get(team2, pd.DataFrame()), theme.team_color(team2)
        )


def _render_top_strip(result: dict[str, object], team1: str, team2: str) -> None:
    """Render head-to-head, venue, toss, and recent-form facts.

    Venue-specific numbers are labelled "at <venue>" or "at this venue".
    Career/overall numbers are labelled "overall" so the two are never mixed.
    """
    overall = result.get("head_to_head_overall") or result.get("head_to_head") or {}
    at_venue = result.get("head_to_head_at_venue")
    venue = result.get("venue_stats", {})
    toss = result.get("toss_trend", pd.DataFrame())
    all_stadiums = bool(result.get("all_stadiums"))
    breakdown = result.get("venue_breakdown", pd.DataFrame())
    venue_name = str(result.get("venue") or "this venue")
    overall_counts = _h2h_counts(overall)

    overall_card = {
        "label": "Overall head-to-head",
        "value": f"{overall_counts['wins1']} – {overall_counts['wins2']}",
        "sub": _h2h_sub(overall_counts, "All venues"),
        "accent": theme.team_color(team1),
    }

    if all_stadiums:
        venues_covered = (
            int(breakdown["venue"].nunique())
            if isinstance(breakdown, pd.DataFrame) and not breakdown.empty
            else 0
        )
        cards = [
            overall_card,
            {
                "label": "Venue",
                "value": ALL_STADIUMS_LABEL,
                "sub": "Venue-specific rules are skipped, not guessed",
                "accent": "#64748B",
            },
            {
                "label": "Stadiums covered",
                "value": components.int_fmt(venues_covered),
                "sub": "Stadiums where either team has played",
                "accent": "#2563EB",
            },
            {
                "label": "Pitch and toss",
                "value": "Not selected",
                "sub": "Pick one stadium for chase and toss trends",
                "accent": "#F59E0B",
            },
        ]
        theme.stat_grid(cards, columns=4)
        _render_recent_form(result, team1, team2)
        _render_venue_breakdown(breakdown, team1, team2)
        return

    venue_counts = _h2h_counts(at_venue)
    venue_has_matches = bool(at_venue and at_venue.get("has_matches"))
    if venue_has_matches:
        venue_card = {
            "label": f"Head-to-head at {venue_name}",
            "value": f"{venue_counts['wins1']} – {venue_counts['wins2']}",
            "sub": _h2h_sub(venue_counts, "At this venue"),
            "accent": theme.team_color(team2),
        }
    else:
        # No pair history here: show a clear message, not 0-0 as if it were data.
        venue_card = {
            "label": f"Head-to-head at {venue_name}",
            "value": "No matches",
            "sub": f"{team1} and {team2} have not met here",
            "accent": "#64748B",
        }

    h2h_cols = st.columns([1.55, 1])
    with h2h_cols[0]:
        theme.render_metric_card(
            venue_card["label"],
            str(venue_card["value"]),
            str(venue_card["sub"]),
            str(venue_card["accent"]),
        )
    with h2h_cols[1]:
        theme.render_metric_card(
            overall_card["label"],
            str(overall_card["value"]),
            str(overall_card["sub"]),
            str(overall_card["accent"]),
        )

    if not venue_has_matches:
        theme.notice(
            f"No matches between {team1} and {team2} at {venue_name}. "
            "Showing the overall head-to-head instead."
        )

    toss_value = "No data"
    toss_sub = "No decided matches at this venue"
    if isinstance(toss, pd.DataFrame) and not toss.empty:
        top = toss.sort_values("decided_matches", ascending=False).iloc[0]
        toss_value = f"{str(top['toss_decision']).title()} · {top['toss_winner_win_pct']:.1f}%"
        toss_sub = (
            f"Toss winner wins · {int(top['decided_matches'])} decided matches"
        )

    venue_cards = [
        {
            "label": "Venue avg 1st innings",
            "value": components.fmt(venue.get("avg_first_innings"), 1),
            "sub": f"At this venue · 2nd innings {components.fmt(venue.get('avg_second_innings'), 1)}",
            "accent": "#2563EB",
        },
        {
            "label": "Chase win %",
            "value": components.fmt(venue.get("chase_win_pct"), 1, "%"),
            "sub": f"At this venue · {int(venue.get('chases') or 0)} chases",
            "accent": "#16A34A",
        },
        {
            "label": "Toss trend",
            "value": toss_value,
            "sub": toss_sub,
            "accent": "#F59E0B",
        },
    ]
    theme.stat_grid(venue_cards, columns=3)

    _render_recent_form(result, team1, team2)


def _render_venue_breakdown(
    breakdown: pd.DataFrame, team1: str, team2: str
) -> None:
    """Show a stadium-by-stadium record for both teams in All-stadiums mode."""
    st.markdown("#### Stadium-by-stadium record")
    if not isinstance(breakdown, pd.DataFrame) or breakdown.empty:
        components.friendly_empty(
            "No shared stadium history between these teams yet."
        )
        return

    ordered = (
        breakdown.sort_values(["matches", "venue"], ascending=[False, True])
        .groupby("venue", sort=False)
        .head(2)
    )
    # Keep the busiest 10 stadiums so the chart stays readable on a phone.
    venues = ordered.groupby("venue")["matches"].sum().nlargest(10).index.tolist()
    chart_frame = ordered[ordered["venue"].isin(venues)]

    display = breakdown.sort_values(
        ["matches", "venue"], ascending=[False, True]
    )[
        [
            "venue",
            "team",
            "matches",
            "wins",
            "losses",
            "win_pct",
            "avg_first_innings",
            "avg_chase",
            "reliability",
        ]
    ].rename(
        columns={
            "win_pct": "Win %",
            "avg_first_innings": "Avg 1st innings",
            "avg_chase": "Avg chase",
            "reliability": "Sample",
        }
    )
    st.dataframe(display, hide_index=True, use_container_width=True)

    fig = go.Figure()
    for team, color in (
        (team1, theme.team_color(team1)),
        (team2, theme.team_color(team2)),
    ):
        subset = chart_frame[chart_frame["team"] == team]
        if subset.empty:
            continue
        fig.add_trace(
            go.Bar(
                x=subset["venue"],
                y=subset["win_pct"],
                name=team,
                marker_color=color,
                customdata=subset[["matches", "wins"]].to_numpy(),
                hovertemplate=(
                    "%{x}<br>%{y:.1f}% wins<br>"
                    "%{customdata[1]} of %{customdata[0]} matches<extra>"
                    + team
                    + "</extra>"
                ),
            )
        )
    fig.update_layout(
        barmode="group",
        yaxis=dict(title="Win %", range=[0, 100]),
        xaxis_title=None,
        legend_title=None,
    )
    theme.show_figure(fig, height=330)

    best = breakdown.sort_values(
        ["win_pct", "matches"], ascending=False
    ).iloc[0]
    theme.insight(
        f"Best stadium record in this set: {best['team']} at {best['venue']} "
        f"with {int(best['wins'])} wins from {int(best['decided_matches'])} "
        f"decided matches ({best['win_pct']:.1f}%). Small samples are labelled."
    )
    st.caption(
        "Win % counts decided matches only. No-result games are kept in the "
        "match count but excluded from the percentage."
    )


def _xi_selector(
    team: str,
    xi_result: dict[str, object],
    key: str,
) -> list[str]:
    """Render one team's squad pool selector and return the chosen XI."""
    pool = xi_result.get("pool")
    xi = xi_result.get("xi")
    season = xi_result.get("season")

    theme.team_header(
        team,
        f"Likely XI · season {season} · pool {len(pool) if isinstance(pool, pd.DataFrame) else 0} players (all venues)",
    )
    if isinstance(pool, pd.DataFrame) and pool.empty:
        message = xi_result.get("message") or "No squad data available."
        components.friendly_empty(
            f"{message} Add players to data/squads/squad_override.csv to preview "
            "a new or historic franchise."
        )
        return []

    if xi_result.get("message"):
        st.caption(str(xi_result["message"]))

    names = (
        pool.sort_values(["weight", "matches"], ascending=False)["player"]
        .drop_duplicates()
        .tolist()
    )
    default = (
        xi["player"].tolist() if isinstance(xi, pd.DataFrame) and not xi.empty else []
    )
    selected = st.multiselect(
        "Swap players (squad pool)",
        options=names,
        default=default,
        max_selections=11,
        key=key,
        format_func=data.display_label,
        help="Pick any 11 players from the data-derived squad pool. Every card recalculates.",
    )
    if len(selected) != 11:
        st.caption(
            f"{len(selected)} player(s) selected. Pick 11 for a complete preview; "
            "cards still work with fewer."
        )
    return selected


def _render_xi_cards(
    team: str,
    opponent: str,
    venue: str,
    selected: list[str],
    opponent_xi: list[str],
) -> None:
    """Render every selected player's lightweight tile, computing full cards
    lazily only when the user asks for details.

    Full player cards run several aggregate queries (venue, opponent, form,
    phase, matchups). Computing all 22 eagerly on every render is the biggest
    cost of this page, so cards are cached in session state and only built on
    demand.
    """
    accent = theme.team_color(team)
    if not selected:
        components.friendly_empty("No XI selected yet.")
        return

    computed_key = f"computed_cards_{team}"
    computed = set(st.session_state.get(computed_key, []))

    for player in selected:
        card_key = f"player_card_{team}_{player}"
        display = data.display_name(player)
        role = data.player_role(player)
        with st.expander(
            f"{display} · {role.title()}"
            + (" · details loaded" if player in computed else "")
        ):
            if player in computed:
                card = st.session_state.get(card_key)
                if card is not None:
                    components.render_player_card(card, accent)
            else:
                if st.button(
                    "Show player details",
                    key=f"btn_details_{team}_{player}",
                    use_container_width=True,
                ):
                    card = data.player_card(
                        player, team, opponent, venue, opponent_xi
                    )
                    new_computed = set(computed)
                    new_computed.add(player)
                    st.session_state[computed_key] = list(new_computed)
                    st.session_state[card_key] = card
                    st.rerun()


@st.fragment
def _render_matchups(
    team1: str, team2: str, selected1: list[str], selected2: list[str]
) -> None:
    """Render the top batter-vs-bowler pairs and a full matchup dashboard."""
    st.markdown("## Key matchups")
    st.caption(
        "Career batter-vs-bowler record across all venues · not venue-specific"
    )
    if not selected1 or not selected2:
        components.friendly_empty("Select at least one player from each side to build matchups.")
        return

    matchups = data.key_matchups(selected1, selected2)
    if matchups.empty:
        components.friendly_empty(
            "No batter-bowler history between these XIs yet. Try another pairing."
        )
        return

    labels = {
        "A batting vs B bowling": f"{team1} batting vs {team2} bowling",
        "B batting vs A bowling": f"{team2} batting vs {team1} bowling",
    }
    tabs = st.tabs([labels["A batting vs B bowling"], labels["B batting vs A bowling"]])
    for tab, direction in zip(tabs, labels):
        with tab:
            subset = matchups[matchups["direction"] == direction].copy()
            if subset.empty:
                components.friendly_empty("No history for this direction.")
                continue
            display = subset[
                [
                    "batter",
                    "bowler",
                    "balls",
                    "runs",
                    "strike_rate",
                    "dismissals",
                    "dot_ball_pct",
                    "reliability",
                ]
            ].rename(
                columns={
                    "strike_rate": "SR",
                    "dot_ball_pct": "Dot %",
                    "reliability": "Sample",
                }
            )
            display = components.display_frame(
                display, columns=("batter", "bowler")
            )
            st.dataframe(display, hide_index=True, use_container_width=True)
            components.download_csv(
                display,
                f"matchups_{direction.replace(' ', '_').lower()}.csv",
                key=f"matchups_{direction}",
            )
            top = subset.sort_values(
                ["dismissals", "balls"], ascending=False
            ).iloc[0]
            if int(top["balls"]) > 0:
                theme.insight(
                    f"{data.display_name(top['batter'])} has "
                    f"{int(top['runs'])} runs off {int(top['balls'])} balls "
                    f"against {data.display_name(top['bowler'])} "
                    f"(SR {top['strike_rate']:.2f}) with "
                    f"{int(top['dismissals'])} dismissal(s)."
                )
            else:
                theme.insight(
                    "No ball-by-ball history for these pairs yet; the table is "
                    "shown so you can see the size of the sample."
                )

    # Full dashboard for the single most-used pair across both directions.
    best = matchups.sort_values(["balls", "dismissals"], ascending=False).iloc[0]
    if str(best["direction"]) == labels["A batting vs B bowling"]:
        batting_team, bowling_team = team1, team2
    else:
        batting_team, bowling_team = team2, team1
    st.markdown("### Matchup dashboard")
    components.render_matchup_dashboard(
        str(best["batter"]),
        str(best["bowler"]),
        batting_team,
        bowling_team,
    )


def render() -> None:
    get_filters()
    model_data.warm_cache()
    theme.page_header(
        "🏏 Match Preview",
        "Pick two teams and a venue. Every number is built from historical IPL ball-by-ball data.",
    )
    st.info(
        "**How to use:** Pick two teams and a venue (or “All stadiums”). The page shows "
        "head-to-head records, venue scoring and toss trends, recent form, likely XIs you "
        "can customise, 22 player cards with context stats, and key batter-vs-bowler matchups. "
        "Swap players in the XI selectors to test your own combinations.",
        icon="💡",
    )
    team1, team2, venue = _team_controls()

    result = data.team_preview(team1, team2, venue)
    if result.get("message"):
        st.warning(str(result["message"]))
        return

    _render_top_strip(result, team1, team2)
    if result.get("all_stadiums"):
        st.markdown(
            "<span class='chip neutral'>Venue not selected: venue-only rules "
            "are skipped, not guessed</span>",
            unsafe_allow_html=True,
        )
    theme.notice(
        "Likely XI is a data-based estimate, not the official lineup. "
        "Swap players below to test your own combinations."
    )

    with st.spinner("Building likely XIs and player cards…"):
        xi_result1 = data.likely_xi(team1)
        xi_result2 = data.likely_xi(team2)

        col1, col2 = st.columns(2, gap="large")
        with col1:
            selected1 = _xi_selector(team1, xi_result1, "xi_team1")
        with col2:
            selected2 = _xi_selector(team2, xi_result2, "xi_team2")

        with col1:
            _render_xi_cards(team1, team2, venue, selected1, selected2)
        with col2:
            _render_xi_cards(team2, team1, venue, selected2, selected1)

    _render_matchups(team1, team2, selected1, selected2)
    theme.disclaimer(
        "Based on historical data. For learning and analysis only, not betting advice."
    )
