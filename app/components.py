"""Shared UI components for the Streamlit pages."""

from __future__ import annotations

import html
from typing import Iterable, Sequence

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import data, theme
from src import preview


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


def searchable_player(
    label: str,
    key: str,
    default: str | None = None,
    exclude: Sequence[str] = (),
    help_text: str | None = None,
) -> str | None:
    """Render a partial-text search box plus a player selector.

    Streamlit select boxes search from the start of a label in some versions,
    so a text box first makes "Kohli" find "V Kohli" reliably on a phone.
    """
    names = data.player_names()
    if exclude:
        names = [name for name in names if name not in set(exclude)]
    query = st.text_input(
        f"Search {label.lower()}",
        key=f"{key}_search",
        placeholder="Type part of a name, e.g. Kohli or Bumrah",
        help=help_text,
    )
    filtered = (
        [name for name in names if query.strip().casefold() in name.casefold()]
        if query.strip()
        else names
    )
    if not filtered:
        st.warning(f"No player name contains “{query}”. Try a shorter spelling.")
        return None
    index = filtered.index(default) if default in filtered else 0
    # A query-specific key avoids a stale selection when the option list shrinks.
    widget_key = f"{key}_{abs(hash(query.strip().casefold())) % 100_000}"
    return st.selectbox(label, filtered, index=index, key=widget_key)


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


def render_player_card(card: dict[str, object], accent: str | None = None) -> None:
    """Render one expandable player card with all preview context."""
    player = str(card.get("player", "Unknown"))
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
            f"{theme.reliability_badge(badge)} "
            f"<span class='chip neutral'>Role: {html.escape(role)}</span> "
            f"<span class='chip neutral'>Season {int_fmt(card.get('season', {}).get('matches') if isinstance(card.get('season'), dict) else 0)} matches</span>",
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
            st.caption(f"At {card.get('venue', 'venue')}")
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
            st.caption(f"Versus {card.get('opponent', 'opponent')}")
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

        st.markdown("#### Form (last 5 matches)")
        _render_form_chart(card, accent)

        st.markdown("#### Phase profile")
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
