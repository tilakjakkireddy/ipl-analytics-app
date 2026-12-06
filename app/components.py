"""Shared UI components for the Streamlit pages."""

from __future__ import annotations

import html
import re
from typing import Iterable, Sequence

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import data, theme
from src import config, preview

ALL_STADIUMS = config.ALL_STADIUMS_LABEL


def fmt(value: object, digits: int = 2, suffix: str = "") -> str:
    """Format a number for a card, using an em dash for missing values."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "—"
    if isinstance(value, (int,)) and not isinstance(value, bool):
        return f"{value:,}{suffix}"
    try:
        if pd.isna(value):
            return "—"
    except (TypeError, ValueError):
        pass
    if isinstance(value, float):
        return f"{value:,.{digits}f}{suffix}"
    return f"{value}{suffix}"


def int_fmt(value: object) -> str:
    """Format an integer count, using an em dash for missing values."""
    if value is None:
        return "—"
    try:
        if pd.isna(value):
            return "—"
    except (TypeError, ValueError):
        pass
    return f"{int(value):,}"


def download_csv(
    frame: pd.DataFrame,
    filename: str,
    label: str = "⬇️ Download CSV",
    key: str | None = None,
) -> None:
    """Render a CSV download button for a table."""
    if frame is None or frame.empty:
        return
    st.download_button(
        label,
        data=frame.to_csv(index=False).encode("utf-8-sig"),
        file_name=filename,
        mime="text/csv",
        key=key,
        use_container_width=False,
    )


def friendly_empty(message: str, icon: str = "📭") -> None:
    """Show a friendly empty-data message instead of an exception."""
    st.info(f"{icon} {message}")


def display_frame(
    frame: pd.DataFrame,
    columns: Sequence[str] = ("player", "batter", "bowler"),
    add_keys: bool = True,
) -> pd.DataFrame:
    """Copy a frame and show full player names in player-named columns.

    The short Cricsheet name is kept in a sibling ``<column>_key`` column so
    CSV exports and debugging stay traceable.
    """
    if frame is None or frame.empty:
        return frame
    display = frame.copy()
    for column in columns:
        if column not in display.columns:
            continue
        keys = display[column].astype(str)
        display[column] = keys.map(data.display_name)
        key_column = f"{column}_key"
        if add_keys and key_column not in display.columns:
            position = list(display.columns).index(column) + 1
            display.insert(position, key_column, keys)
    return display


def _initials(name: str) -> str:
    """Return two initials for the photo fallback avatar."""
    parts = [part for part in re.split(r"\s+", name.strip()) if part]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def avatar_html(
    player_key: str,
    team: str = "",
    size: int = 72,
) -> str:
    """Return a fixed-size photo avatar with an initials fallback.

    The image is lazy-loaded and sits above the initials. If the URL fails,
    ``onerror`` removes the image and the initials show through; the fixed size
    means the layout never jumps.
    """
    full = data.display_name(player_key)
    short = data.short_name(player_key)
    url = data.image_url(player_key)
    accent = theme.team_color(team) if team else "#475467"
    initials = _initials(full or short)
    style = (
        f"width:{size}px;height:{size}px;"
        f"font-size:{max(12, int(size * 0.34))}px;"
        f"--avatar-accent:{accent};"
    )
    image = ""
    if url:
        image = (
            f"<img src='{html.escape(url, quote=True)}' "
            f"alt='{html.escape(full, quote=True)}' loading='lazy' "
            "onerror=\"this.remove()\">"
        )
    return (
        f"<div class='ipl-avatar' style='{style}'>"
        f"<span class='ipl-avatar-initials'>{html.escape(initials)}</span>"
        f"{image}</div>"
    )


def player_hero(
    player_key: str,
    team: str,
    role: str | None = None,
    badge: str | None = None,
    subtitle: str | None = None,
) -> None:
    """Render a large player identity card with photo, full name, and team."""
    accent = theme.team_color(team)
    full = data.display_name(player_key)
    short = data.short_name(player_key)
    short_line = (
        f"<div class='ipl-hero-short'>{html.escape(short)}</div>"
        if full != short
        else ""
    )
    role_chip = (
        f"<span class='chip neutral'>{html.escape(role.title())}</span>"
        if role
        else ""
    )
    badge_html = theme.reliability_badge(badge) if badge else ""
    sub_line = (
        f"<div class='ipl-hero-sub'>{html.escape(subtitle)}</div>"
        if subtitle
        else ""
    )
    st.markdown(
        f"<div class='ipl-hero' style='--hero-accent:{accent}'>"
        f"{avatar_html(player_key, team, 84)}"
        "<div class='ipl-hero-body'>"
        f"<div class='ipl-hero-name'>{html.escape(full)}</div>"
        f"{short_line}"
        f"<div class='ipl-hero-meta'>{role_chip}"
        f"<span class='chip team'>{html.escape(team)}</span>{badge_html}</div>"
        f"{sub_line}</div></div>",
        unsafe_allow_html=True,
    )


def searchable_player(
    label: str,
    key: str,
    default: str | None = None,
    exclude: Sequence[str] = (),
    help_text: str | None = None,
) -> str | None:
    """Render a partial-text search box plus a player selector.

    Matching checks the full name, the Cricsheet short name, and every word in
    the query, so "kohli", "virat", and "V Kohli" all find the same player. The
    selector returns the short internal key; the visible label is the full name.
    """
    names = data.player_names()
    if exclude:
        names = [name for name in names if name not in set(exclude)]
    query = st.text_input(
        f"Search {label.lower()}",
        key=f"{key}_search",
        placeholder="Type part of a name, e.g. Kohli, Virat, or Bumrah",
        help=help_text,
    )
    tokens = query.strip().casefold().split()

    def matches(name: str) -> bool:
        full = data.display_name(name).casefold()
        short = name.casefold()
        return all(token in full or token in short for token in tokens)

    filtered = [name for name in names if not tokens or matches(name)]
    if not filtered:
        st.warning(f"No player name contains “{query}”. Try a shorter spelling.")
        return None
    index = filtered.index(default) if default in filtered else 0
    # A query-specific key avoids a stale selection when the option list shrinks.
    widget_key = f"{key}_{abs(hash(query.strip().casefold())) % 100_000}"
    return st.selectbox(
        label,
        filtered,
        index=index,
        format_func=data.display_label,
        key=widget_key,
    )


def recent_form_block(label: str, recent: pd.DataFrame, accent: str) -> None:
    """Render a team's last-five result chips."""
    if recent is None or recent.empty:
        st.caption(f"{label}: no recent matches.")
        return
    chips = theme.form_chips(recent["result"].tolist())
    opponents = " · ".join(str(value) for value in recent["opponent"].head(5))
    st.markdown(
        f"<div style='font-size:0.78rem;color:#667085;font-weight:600'>{html.escape(label)}</div>"
        f"{chips}"
        f"<div style='font-size:0.72rem;color:#667085'>{html.escape(opponents)}</div>",
        unsafe_allow_html=True,
    )


def _card_reliability(card: dict[str, object]) -> str:
    """Choose one overall badge from the card's context samples."""
    tags: list[str] = []
    for key in ("season", "venue_stats", "vs_team"):
        block = card.get(key, {})
        if isinstance(block, dict):
            for role in ("batting", "bowling"):
                part = block.get(role, {})
                if isinstance(part, dict) and part.get("reliability"):
                    tags.append(str(part["reliability"]))
    form = card.get("form", {})
    if isinstance(form, dict):
        summary = form.get("summary", {})
        if isinstance(summary, dict):
            for role in ("batting", "bowling"):
                part = summary.get(role, {})
                if isinstance(part, dict) and part.get("reliability"):
                    tags.append(str(part["reliability"]))
    if preview.RELIABLE in tags:
        return preview.RELIABLE
    if preview.LIMITED in tags:
        return preview.LIMITED
    return preview.NO_DATA


def _record_line(block: dict[str, object], role: str) -> str:
    """Return a compact batting or bowling record line."""
    if role == "batting":
        return (
            f"{int_fmt(block.get('runs'))} runs · "
            f"{int_fmt(block.get('balls_faced'))} balls · "
            f"SR {fmt(block.get('strike_rate'))}"
        )
    return (
        f"{int_fmt(block.get('wickets'))} wkts · "
        f"{int_fmt(block.get('legal_balls'))} balls · "
        f"Econ {fmt(block.get('economy'))}"
    )


def _render_form_chart(card: dict[str, object], accent: str) -> None:
    """Render the last-five-match mini chart and its insight line."""
    form = card.get("form", {})
    matches = form.get("matches") if isinstance(form, dict) else None
    if not isinstance(matches, pd.DataFrame) or matches.empty:
        st.caption("No recent match rows for this player.")
        return

    labels = [str(value)[5:10] for value in matches["date"]]
    runs = matches["runs"].astype(int)
    wickets = matches["wickets"].astype(int)
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=labels,
            y=runs,
            name="Runs",
            marker_color=accent,
            text=runs.tolist(),
            textposition="outside",
            cliponaxis=False,
        )
    )
    if int(wickets.sum()) > 0:
        fig.add_trace(
            go.Scatter(
                x=labels,
                y=wickets,
                name="Wickets",
                mode="lines+markers",
                line=dict(color="#111827", width=2),
                marker=dict(size=7),
                yaxis="y2",
            )
        )
    fig.update_layout(
        yaxis=dict(title="Runs", rangemode="tozero"),
        yaxis2=dict(
            title="Wkts",
            overlaying="y",
            side="right",
            showgrid=False,
            rangemode="tozero",
            dtick=1,
        ),
    )
    theme.show_figure(fig, height=220)
    bat = form["summary"]["batting"]
    bowl = form["summary"]["bowling"]
    theme.insight(
        f"Last {len(matches)} matches: {int_fmt(bat['runs'])} runs at "
        f"SR {fmt(bat['strike_rate'])}, plus {int_fmt(bowl['wickets'])} wickets."
    )


def _render_phase_table(card: dict[str, object]) -> None:
    """Render the phase profile table for the player's main role."""
    phase = card.get("phase")
    if not isinstance(phase, pd.DataFrame) or phase.empty:
        st.caption("No phase data.")
        return
    role = str(card.get("role", ""))
    if role in {"bowler"}:
        display = phase[
            [
                "phase",
                "bowling_balls",
                "bowling_runs",
                "bowling_wickets",
                "bowling_economy",
                "bowling_reliability",
            ]
        ].rename(
            columns={
                "bowling_balls": "balls",
                "bowling_runs": "runs",
                "bowling_wickets": "wkts",
                "bowling_economy": "economy",
                "bowling_reliability": "reliability",
            }
        )
    else:
        display = phase[
            [
                "phase",
                "batting_balls",
                "batting_runs",
                "batting_strike_rate",
                "batting_reliability",
            ]
        ].rename(
            columns={
                "batting_balls": "balls",
                "batting_runs": "runs",
                "batting_strike_rate": "strike rate",
                "batting_reliability": "reliability",
            }
        )
    display = display.copy()
    display["phase"] = display["phase"].str.title()
    st.dataframe(display, hide_index=True, use_container_width=True)


def _render_reason_list(items: Iterable[dict[str, object]], kind: str) -> None:
    """Render advantages or disadvantages as chips with reasons."""
    label = "Advantage" if kind == "adv" else "Disadvantage"
    for item in items:
        reason = html.escape(str(item.get("reason", "")))
        sample = html.escape(str(item.get("sample", "")))
        reliability = html.escape(str(item.get("reliability", "")))
        st.markdown(
            f"<div class='ipl-reason'>"
            f"<span class='chip {kind}'>{label}</span> {reason} "
            f"<span style='color:#667085'>· {sample} · {reliability}</span>"
            f"</div>",
            unsafe_allow_html=True,
        )


def _matchup_bundle(
    batter: str, bowler: str
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return summary, by-season, and by-phase frames for one direction."""
    try:
        summary = data.batter_vs_bowler(batter, bowler)
    except ValueError:
        summary = pd.DataFrame()
    season = data.batter_vs_bowler_breakdown(batter, bowler, "season")
    phase = data.batter_vs_bowler_breakdown(batter, bowler, "phase")
    return summary, season, phase


def _matchup_tiles(
    batter: str,
    bowler: str,
    summary: pd.DataFrame,
    season: pd.DataFrame,
) -> str:
    """Render the seven matchup stat tiles and return the reliability badge."""
    row = summary.iloc[0]
    balls = int(row["balls"])
    badge = preview.reliability_tag(balls, config.RELIABILITY_BATTER_BOWLER_BALLS)
    fours = int(season["fours"].sum()) if not season.empty else 0
    sixes = int(season["sixes"].sum()) if not season.empty else 0
    dismissals = int(row["dismissals"])
    average = (
        f"{int(row['runs']) / dismissals:.2f}" if dismissals else "—"
    )
    theme.stat_grid(
        [
            {
                "label": "Balls faced",
                "value": int_fmt(balls),
                "sub": f"{int(row['deliveries'])} deliveries",
                "accent": "#2563EB",
            },
            {
                "label": "Runs",
                "value": int_fmt(row["runs"]),
                "sub": f"{fours} fours · {sixes} sixes",
                "accent": "#E23744",
            },
            {
                "label": "Dismissals",
                "value": int_fmt(dismissals),
                "sub": f"{data.display_name(bowler)} credited",
                "accent": "#B42318",
            },
            {
                "label": "Strike rate",
                "value": fmt(row["strike_rate"]),
                "sub": "Runs per 100 balls",
                "accent": "#16A34A",
            },
            {
                "label": "Dot ball %",
                "value": fmt(row["dot_ball_pct"], 1, "%"),
                "sub": f"{int(row['dot_balls'])} dot balls",
                "accent": "#64748B",
            },
            {
                "label": "Boundaries",
                "value": int_fmt(fours + sixes),
                "sub": f"{fours} fours · {sixes} sixes",
                "accent": "#F59E0B",
            },
            {
                "label": "Average",
                "value": average,
                "sub": "Runs per dismissal",
                "accent": "#7C3AED",
            },
        ],
        columns=4,
    )
    dot = float(row["dot_ball_pct"]) if pd.notna(row["dot_ball_pct"]) else 0.0
    st.progress(
        min(1.0, max(0.0, dot / 100.0)),
        text=f"Dot ball share: {dot:.1f}% of {balls} balls",
    )
    return badge


def _matchup_season_chart(batter: str, season: pd.DataFrame, accent: str) -> None:
    """Render runs by season with a strike-rate line."""
    if season.empty:
        st.caption("No season split for this pair.")
        return
    labels = season["season_year"].astype(str).tolist()
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=labels,
            y=season["runs"],
            name="Runs",
            marker_color=accent,
            text=season["runs"].astype(int).tolist(),
            textposition="outside",
            cliponaxis=False,
        )
    )
    fig.add_trace(
        go.Scatter(
            x=labels,
            y=season["strike_rate"],
            name="Strike rate",
            mode="lines+markers",
            line=dict(color="#111827", width=2),
            marker=dict(size=7),
            yaxis="y2",
        )
    )
    fig.update_layout(
        yaxis=dict(title="Runs", rangemode="tozero"),
        yaxis2=dict(title="SR", overlaying="y", side="right", showgrid=False),
        hovermode="x unified",
    )
    theme.show_figure(fig, height=260)
    best = season.loc[season["runs"].idxmax()]
    theme.insight(
        f"{data.display_name(batter)} has {int(season['runs'].sum())} runs in this "
        f"matchup; the best season is {int(best['season_year'])} with "
        f"{int(best['runs'])} runs at SR {best['strike_rate']:.2f}."
    )


def _matchup_phase_chart(batter: str, phase: pd.DataFrame, accent: str) -> None:
    """Render strike rate by phase with the ball count in the label."""
    if phase.empty:
        st.caption("No phase split for this pair.")
        return
    order = {"powerplay": 0, "middle": 1, "death": 2}
    phase = phase.copy()
    phase["_order"] = phase["phase"].map(order).fillna(9)
    phase = phase.sort_values("_order")
    fig = go.Figure(
        go.Bar(
            x=phase["phase"].str.title(),
            y=phase["strike_rate"],
            marker_color=accent,
            text=[
                f"{value:.1f}<br>{int(balls)} balls"
                for value, balls in zip(phase["strike_rate"], phase["balls"])
            ],
            textposition="outside",
            cliponaxis=False,
        )
    )
    fig.update_layout(
        yaxis=dict(
            title="Strike rate",
            range=[0, max(120, float(phase["strike_rate"].max()) * 1.3)],
        ),
        xaxis_title=None,
    )
    theme.show_figure(fig, height=260)
    best = phase.loc[phase["strike_rate"].idxmax()]
    theme.insight(
        f"Best phase: {str(best['phase']).title()} at SR "
        f"{best['strike_rate']:.2f} from {int(best['balls'])} balls."
    )


def _render_matchup_direction(
    batter: str,
    bowler: str,
    batter_team: str,
    bowler_team: str,
) -> None:
    """Render one direction of a batter-versus-bowler dashboard."""
    summary, season, phase = _matchup_bundle(batter, bowler)
    if summary.empty:
        hero_columns = st.columns(2)
        with hero_columns[0]:
            player_hero(
                batter,
                batter_team,
                data.player_role(batter),
                subtitle="Batting record",
            )
        with hero_columns[1]:
            player_hero(
                bowler,
                bowler_team,
                data.player_role(bowler),
                subtitle="Bowling record",
            )
        friendly_empty(
            f"No ball-by-ball history: {data.display_name(batter)} has not faced "
            f"{data.display_name(bowler)} in the database. Numbers are not invented."
        )
        return

    row = summary.iloc[0]
    badge = preview.reliability_tag(
        int(row["balls"]), config.RELIABILITY_BATTER_BOWLER_BALLS
    )
    left, right = st.columns(2)
    with left:
        player_hero(
            batter,
            batter_team,
            data.player_role(batter),
            subtitle="Batting record",
        )
    with right:
        player_hero(
            bowler,
            bowler_team,
            data.player_role(bowler),
            subtitle="Bowling record",
        )

    st.markdown(
        f"{theme.reliability_badge(badge)} "
        f"<span class='chip neutral'>{int(row['balls'])} balls</span> "
        f"<span class='chip neutral'>{int(row['dismissals'])} dismissals</span>",
        unsafe_allow_html=True,
    )
    _matchup_tiles(batter, bowler, summary, season)

    chart_left, chart_right = st.columns(2)
    with chart_left:
        st.markdown("#### By season")
        _matchup_season_chart(batter, season, theme.team_color(batter_team))
    with chart_right:
        st.markdown("#### By phase")
        _matchup_phase_chart(batter, phase, theme.team_color(bowler_team))

    with st.expander("Show split tables"):
        if not season.empty:
            st.markdown("**By season**")
            st.dataframe(season, hide_index=True, use_container_width=True)
            download_csv(
                season,
                f"matchup_{batter}_vs_{bowler}_by_season.csv",
                key=f"matchup_season_csv_{batter}_{bowler}",
            )
        if not phase.empty:
            st.markdown("**By phase**")
            st.dataframe(phase, hide_index=True, use_container_width=True)
            download_csv(
                phase,
                f"matchup_{batter}_vs_{bowler}_by_phase.csv",
                key=f"matchup_phase_csv_{batter}_{bowler}",
            )


def render_matchup_dashboard(
    player_a: str,
    player_b: str,
    team_a: str,
    team_b: str,
) -> None:
    """Render both directions of a batter-versus-bowler dashboard."""
    st.markdown(
        f"### {data.display_name(player_a)} vs {data.display_name(player_b)}"
    )
    tabs = st.tabs(
        [
            f"{data.display_name(player_a)} batting",
            f"{data.display_name(player_b)} batting",
        ]
    )
    with tabs[0]:
        _render_matchup_direction(player_a, player_b, team_a, team_b)
    with tabs[1]:
        _render_matchup_direction(player_b, player_a, team_b, team_a)



def render_player_card(card: dict[str, object], accent: str | None = None) -> None:
    """Render one expandable player card with all preview context."""
    player_key = str(card.get("player", "Unknown"))
    player = data.display_name(player_key)
    role = str(card.get("role", "unknown")).title()
    badge = _card_reliability(card)
    accent = accent or theme.FALLBACK_COLOR

    if card.get("message") == preview.NO_DATA:
        with st.expander(f"{player} · {role} · No data"):
            st.warning(
                "This player is not in the Cricsheet database yet. "
                "The name is kept, but no numbers are invented."
            )
        return

    with st.expander(f"{player} · {role} · {badge}"):
        st.markdown(
            "<div class='ipl-player-head'>"
            f"{avatar_html(player_key, str(card.get('team', '')), 64)}"
            "<div class='ipl-player-head-body'>"
            f"<div class='ipl-player-full'>{html.escape(player)}</div>"
            + (
                f"<div class='ipl-player-short'>{html.escape(player_key)}</div>"
                if player != player_key
                else ""
            )
            + f"<div class='ipl-player-meta'>{theme.reliability_badge(badge)}"
            f"<span class='chip neutral'>Role: {html.escape(role)}</span>"
            f"<span class='chip neutral'>Overall season "
            f"{int_fmt(card.get('season', {}).get('matches') if isinstance(card.get('season'), dict) else 0)} matches</span>"
            "</div></div></div>",
            unsafe_allow_html=True,
        )

        season = card.get("season", {})
        bat = season.get("batting", {}) if isinstance(season, dict) else {}
        bowl = season.get("bowling", {}) if isinstance(season, dict) else {}
        stat_items = []
        if str(card.get("role")) in {"batter", "all-rounder"}:
            stat_items.extend(
                [
                    {"label": "Season runs", "value": int_fmt(bat.get("runs")), "sub": f"{int_fmt(bat.get('balls_faced'))} balls", "accent": accent},
                    {"label": "Strike rate", "value": fmt(bat.get("strike_rate")), "sub": f"{int_fmt(bat.get('dismissals'))} dismissals", "accent": accent},
                    {"label": "Boundaries", "value": int_fmt(bat.get("boundaries")), "sub": f"{int_fmt(bat.get('sixes'))} sixes", "accent": accent},
                ]
            )
        if str(card.get("role")) in {"bowler", "all-rounder"}:
            stat_items.extend(
                [
                    {"label": "Season wickets", "value": int_fmt(bowl.get("wickets")), "sub": f"{int_fmt(bowl.get('legal_balls'))} balls", "accent": accent},
                    {"label": "Economy", "value": fmt(bowl.get("economy")), "sub": f"avg {fmt(bowl.get('bowling_average'))}", "accent": accent},
                ]
            )
        theme.stat_grid(stat_items, columns=4)

        venue = card.get("venue_stats", {})
        vs_team = card.get("vs_team", {})
        st.markdown("#### Venue and opponent record")
        left, right = st.columns(2)
        with left:
            if str(card.get("venue", "")).strip().casefold() in {
                "all stadiums",
                "all",
            }:
                st.caption("Venue not selected · career and opponent data below")
                st.markdown(
                    "<span class='chip neutral'>Venue split skipped, not estimated</span>",
                    unsafe_allow_html=True,
                )
            else:
                st.caption(f"At {card.get('venue', 'venue')} · this venue")
                if isinstance(venue, dict):
                    vb = venue.get("batting", {})
                    vbowl = venue.get("bowling", {})
                    st.markdown(
                        f"{theme.reliability_badge(str(vb.get('reliability', preview.NO_DATA)))} "
                        f"{html.escape(_record_line(vb, 'batting'))}",
                        unsafe_allow_html=True,
                    )
                    st.markdown(
                        f"{theme.reliability_badge(str(vbowl.get('reliability', preview.NO_DATA)))} "
                        f"{html.escape(_record_line(vbowl, 'bowling'))}",
                        unsafe_allow_html=True,
                    )
        with right:
            st.caption(f"Versus {card.get('opponent', 'opponent')} · career, all venues")
            if isinstance(vs_team, dict):
                tb = vs_team.get("batting", {})
                tbowl = vs_team.get("bowling", {})
                st.markdown(
                    f"{theme.reliability_badge(str(tb.get('reliability', preview.NO_DATA)))} "
                    f"{html.escape(_record_line(tb, 'batting'))}",
                    unsafe_allow_html=True,
                )
                st.markdown(
                    f"{theme.reliability_badge(str(tbowl.get('reliability', preview.NO_DATA)))} "
                    f"{html.escape(_record_line(tbowl, 'bowling'))}",
                    unsafe_allow_html=True,
                )

        st.markdown("#### Form · last 5 matches overall (all venues)")
        _render_form_chart(card, accent)

        st.markdown("#### Phase profile · career, all venues")
        _render_phase_table(card)

        advantages = card.get("advantages", [])
        disadvantages = card.get("disadvantages", [])
        st.markdown("#### Advantages and disadvantages")
        if not advantages and not disadvantages:
            st.caption(
                "No reliable advantage or disadvantage for this context. "
                "Small samples stay neutral by design."
            )
        if isinstance(advantages, list):
            _render_reason_list(advantages, "adv")
        if isinstance(disadvantages, list):
            _render_reason_list(disadvantages, "dis")

        neutral = card.get("neutral", [])
        if isinstance(neutral, list) and neutral:
            st.caption(
                f"{len(neutral)} neutral note(s). A sample below the reliability "
                "threshold is never counted as a strength or weakness."
            )
