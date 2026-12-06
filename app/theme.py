"""Visual theme helpers for the IPL analytics Streamlit app.

Everything here is presentation-only: team colours, small HTML cards, green /
red advantage chips, Plotly sizing, and the global CSS injected once in the
entrypoint. Data always comes from ``app.data`` (which wraps ``src.metrics`` and
``src.preview``).
"""

from __future__ import annotations

import html
from typing import Iterable, Mapping

import plotly.graph_objects as go
import streamlit as st

# Franchise colours. Historic teams fall back to the neutral grey below.
TEAM_COLORS: dict[str, str] = {
    "Chennai Super Kings": "#F9CD05",
    "Deccan Chargers": "#1B4F9C",
    "Delhi Capitals": "#17479E",
    "Gujarat Lions": "#E8A33D",
    "Gujarat Titans": "#1C2C5B",
    "Kochi Tuskers Kerala": "#F58220",
    "Kolkata Knight Riders": "#3A225D",
    "Lucknow Super Giants": "#00AEEF",
    "Mumbai Indians": "#004BA0",
    "Punjab Kings": "#DD1F2D",
    "Pune Warriors": "#2B6CB0",
    "Rajasthan Royals": "#EA1A85",
    "Rising Pune Supergiant": "#6B4FA3",
    "Royal Challengers Bengaluru": "#D11A2A",
    "Sunrisers Hyderabad": "#F26522",
}
FALLBACK_COLOR = "#6B7280"

# A consistent colour order for Plotly charts.
CHART_COLORS = (
    "#E23744",
    "#2563EB",
    "#16A34A",
    "#F59E0B",
    "#7C3AED",
    "#0EA5E9",
    "#DB2777",
    "#64748B",
)

PLOTLY_CONFIG = {"displayModeBar": False, "responsive": True}


def team_color(team: str) -> str:
    """Return a franchise colour, or a neutral grey for unknown teams."""
    return TEAM_COLORS.get(team, FALLBACK_COLOR)


def _contrast_text(hex_color: str) -> str:
    """Pick dark or light text for readable text on a colour."""
    value = hex_color.lstrip("#")
    if len(value) != 6:
        return "#FFFFFF"
    red, green, blue = (int(value[index : index + 2], 16) for index in (0, 2, 4))
    luminance = (0.299 * red + 0.587 * green + 0.114 * blue) / 255
    return "#111827" if luminance > 0.62 else "#FFFFFF"


def inject_theme() -> None:
    """Inject the global mobile-first CSS."""
    st.markdown(
        """
        <style>
        @import url("https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap");
        :root {
            --ipl-border: #E4E7EC;
            --ipl-surface: #FFFFFF;
            --ipl-muted: #667085;
            --ipl-text: #1F2937;
            --ipl-green: #0F7A3D;
            --ipl-green-bg: #E9F8EF;
            --ipl-red: #B42318;
            --ipl-red-bg: #FDECEC;
            --ipl-radius: 14px;
        }
        html, body, [data-testid="stAppViewContainer"] {
            font-family: "Inter", "Segoe UI", system-ui, -apple-system, Roboto, sans-serif;
        }
        .block-container {
            padding-top: 1.1rem;
            padding-bottom: 2.4rem;
            max-width: 1180px;
        }
        /* Soft load animation: content fades and slides up once per rerun. */
        .block-container > div {
            animation: ipl-fade-up 0.42s ease-out both;
        }
        @keyframes ipl-fade-up {
            from { opacity: 0; transform: translateY(10px); }
            to   { opacity: 1; transform: translateY(0); }
        }
        @media (prefers-reduced-motion: reduce) {
            .block-container > div { animation: none; }
            * { transition: none !important; }
        }
        h1, h2, h3 { letter-spacing: -0.02em; }
        h1 { font-size: clamp(1.55rem, 4vw, 2.15rem) !important; }
        h2 { font-size: clamp(1.15rem, 3vw, 1.45rem) !important; }
        .ipl-subtitle { color: var(--ipl-muted); margin-top: -0.45rem; }
        .ipl-card {
            background: var(--ipl-surface);
            border: 1px solid var(--ipl-border);
            border-radius: var(--ipl-radius);
            padding: 0.72rem 0.85rem;
            box-shadow: 0 1px 2px rgba(16, 24, 40, 0.04);
            height: 100%;
            transition: transform 0.18s ease, box-shadow 0.18s ease;
        }
        .ipl-card:hover {
            transform: translateY(-3px);
            box-shadow: 0 8px 20px rgba(16, 24, 40, 0.10);
        }
        .ipl-card .ipl-label {
            color: var(--ipl-muted);
            font-size: 0.72rem;
            font-weight: 600;
            letter-spacing: 0.03em;
            text-transform: uppercase;
        }
        .ipl-card .ipl-value {
            color: var(--ipl-text);
            font-size: 1.18rem;
            font-weight: 750;
            line-height: 1.25;
            margin-top: 0.18rem;
        }
        .ipl-card .ipl-sub {
            color: var(--ipl-muted);
            font-size: 0.76rem;
            margin-top: 0.15rem;
        }
        .team-header {
            border-radius: 12px;
            padding: 0.62rem 0.8rem;
            margin-bottom: 0.55rem;
            font-weight: 750;
            font-size: 1.02rem;
            line-height: 1.25;
        }
        .team-header .team-sub {
            display: block;
            font-size: 0.74rem;
            font-weight: 500;
            opacity: 0.9;
            margin-top: 0.1rem;
        }
        .chip {
            display: inline-block;
            border-radius: 999px;
            padding: 0.21rem 0.55rem;
            font-size: 0.73rem;
            font-weight: 650;
            margin: 0 0.25rem 0.3rem 0;
            border: 1px solid transparent;
        }
        .chip.adv {
            background: var(--ipl-green-bg);
            color: var(--ipl-green);
            border-color: #B7E4C7;
        }
        .chip.dis {
            background: var(--ipl-red-bg);
            color: var(--ipl-red);
            border-color: #F5C2C0;
        }
        .chip.neutral {
            background: #F2F4F7;
            color: #475467;
            border-color: #E4E7EC;
        }
        .chip.reliable { background: var(--ipl-green-bg); color: var(--ipl-green); }
        .chip.limited { background: #FFF7E6; color: #9A5B00; }
        .chip.nodata { background: #F2F4F7; color: #475467; }
        .ipl-note {
            border-left: 4px solid #F59E0B;
            background: #FFFBEB;
            color: #713F12;
            padding: 0.62rem 0.8rem;
            border-radius: 8px;
            font-size: 0.84rem;
            margin: 0.35rem 0 0.75rem 0;
        }
        .ipl-insight {
            color: #344054;
            background: #F8FAFC;
            border: 1px dashed #D0D5DD;
            border-radius: 8px;
            padding: 0.45rem 0.7rem;
            font-size: 0.8rem;
            margin: 0.15rem 0 0.8rem 0;
        }
        .ipl-reason {
            font-size: 0.84rem;
            line-height: 1.4;
            margin: 0.28rem 0 0.55rem 0;
            color: #344054;
        }
        .ipl-reason strong { font-weight: 700; }
        .ipl-form-row {
            display: flex;
            gap: 0.28rem;
            flex-wrap: wrap;
            margin: 0.25rem 0 0.15rem 0;
        }
        .ipl-form {
            border-radius: 6px;
            padding: 0.16rem 0.44rem;
            font-size: 0.72rem;
            font-weight: 700;
        }
        .ipl-form.won { background: #E9F8EF; color: #0F7A3D; }
        .ipl-form.lost { background: #FDECEC; color: #B42318; }
        .ipl-form.nr { background: #F2F4F7; color: #475467; }
        .ipl-disclaimer {
            color: #667085;
            font-size: 0.78rem;
            border-top: 1px solid var(--ipl-border);
            padding-top: 0.7rem;
            margin-top: 1.1rem;
        }
        /* Player photo avatar: fixed size so the layout never jumps. */
        .ipl-avatar {
            position: relative;
            flex: 0 0 auto;
            border-radius: 50%;
            overflow: hidden;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            background: linear-gradient(135deg, var(--avatar-accent, #475467), #111827);
            color: #FFFFFF;
            font-weight: 800;
            letter-spacing: 0.02em;
            border: 2px solid rgba(255, 255, 255, 0.75);
            box-shadow: 0 2px 6px rgba(16, 24, 40, 0.18);
        }
        .ipl-avatar img {
            position: absolute;
            inset: 0;
            width: 100%;
            height: 100%;
            object-fit: cover;
            object-position: top center;
        }
        .ipl-avatar-initials { line-height: 1; }
        /* Big identity card used by the matchup dashboard and previews. */
        .ipl-hero {
            display: flex;
            align-items: center;
            gap: 0.8rem;
            padding: 0.85rem 0.9rem;
            border-radius: var(--ipl-radius);
            border: 1px solid var(--ipl-border);
            border-left: 5px solid var(--hero-accent, #475467);
            background: var(--ipl-surface);
            box-shadow: 0 1px 3px rgba(16, 24, 40, 0.06);
            transition: transform 0.18s ease, box-shadow 0.18s ease;
            margin-bottom: 0.55rem;
        }
        .ipl-hero:hover {
            transform: translateY(-2px);
            box-shadow: 0 10px 22px rgba(16, 24, 40, 0.10);
        }
        .ipl-hero-body { min-width: 0; }
        .ipl-hero-name {
            font-size: 1.06rem;
            font-weight: 800;
            color: var(--ipl-text);
            line-height: 1.2;
            overflow-wrap: anywhere;
        }
        .ipl-hero-short {
            color: var(--ipl-muted);
            font-size: 0.74rem;
            margin-top: 0.1rem;
        }
        .ipl-hero-meta { margin-top: 0.35rem; }
        .ipl-hero-sub {
            color: var(--ipl-muted);
            font-size: 0.76rem;
            margin-top: 0.2rem;
        }
        .ipl-player-head {
            display: flex;
            align-items: center;
            gap: 0.65rem;
            margin-bottom: 0.55rem;
        }
        .ipl-player-head-body { min-width: 0; }
        .ipl-player-full {
            font-weight: 750;
            font-size: 0.98rem;
            color: var(--ipl-text);
            line-height: 1.2;
        }
        .ipl-player-short {
            color: var(--ipl-muted);
            font-size: 0.72rem;
        }
        .ipl-player-meta { margin-top: 0.28rem; }
        /* Smooth progress bars (dot-ball share and similar). */
        div[data-testid="stProgress"] div {
            transition: width 0.6s cubic-bezier(0.22, 1, 0.36, 1);
        }
        div[data-testid="stProgress"] > div > div > div {
            border-radius: 999px;
        }
        /* Softer tabs and expanders so sections feel related. */
        button[data-baseweb="tab"] {
            transition: color 0.18s ease, border-color 0.18s ease;
        }
        div[data-testid="stExpander"] {
            transition: box-shadow 0.18s ease, border-color 0.18s ease;
        }
        div[data-testid="stExpander"]:hover {
            border-color: #C7CDD6;
            box-shadow: 0 6px 16px rgba(16, 24, 40, 0.07);
        }
        /* Dark mode: keep custom cards readable instead of white-on-white. */
        @media (prefers-color-scheme: dark) {
            :root {
                --ipl-border: #2A3441;
                --ipl-surface: #161C24;
                --ipl-muted: #9AA7B8;
                --ipl-text: #E6EAF0;
                --ipl-green-bg: #123524;
                --ipl-red-bg: #3A1717;
            }
            .ipl-card, .ipl-hero, div[data-testid="stExpander"] {
                box-shadow: none;
            }
            .ipl-insight { background: #111820; color: #C7D0DB; border-color: #2A3441; }
            .ipl-note { background: #2A210F; color: #F5D08A; border-left-color: #B7791F; }
            .chip.neutral, .chip.nodata { background: #1F2731; color: #C7D0DB; border-color: #2A3441; }
            .ipl-form.won { background: #123524; color: #7BE0A2; }
            .ipl-form.lost { background: #3A1717; color: #FCA5A5; }
            .ipl-form.nr { background: #1F2731; color: #C7D0DB; }
        }
        div[data-testid="stExpander"] {
            border: 1px solid var(--ipl-border);
            border-radius: 12px;
            background: var(--ipl-surface);
            margin-bottom: 0.45rem;
        }
        div[data-testid="stExpander"] summary { font-size: 0.9rem; }
        @media (max-width: 640px) {
            .block-container { padding-left: 0.7rem; padding-right: 0.7rem; }
            .ipl-card { padding: 0.6rem 0.65rem; }
            .ipl-card .ipl-value { font-size: 1rem; }
            div[data-testid="stExpander"] summary { font-size: 0.84rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def page_header(title: str, subtitle: str = "") -> None:
    """Render a consistent page title and optional subtitle."""
    st.title(title)
    if subtitle:
        st.markdown(f"<p class='ipl-subtitle'>{html.escape(subtitle)}</p>", unsafe_allow_html=True)


def insight(text: str) -> None:
    """Render a one-line chart insight built from real numbers."""
    st.markdown(
        f"<div class='ipl-insight'>💡 {html.escape(text)}</div>",
        unsafe_allow_html=True,
    )


def notice(text: str) -> None:
    """Render a small amber notice."""
    st.markdown(
        f"<div class='ipl-note'>{html.escape(text)}</div>",
        unsafe_allow_html=True,
    )


def disclaimer(text: str) -> None:
    """Render the project disclaimer."""
    st.markdown(
        f"<div class='ipl-disclaimer'>{html.escape(text)}</div>",
        unsafe_allow_html=True,
    )


def metric_card(
    label: str,
    value: str,
    sub: str = "",
    accent: str | None = None,
) -> str:
    """Return HTML for one compact metric card."""
    accent_style = ""
    if accent:
        accent_style = (
            f"border-left:4px solid {accent};"
            "padding-left:0.68rem;"
        )
    sub_html = (
        f"<div class='ipl-sub'>{html.escape(sub)}</div>" if sub else ""
    )
    return (
        f"<div class='ipl-card' style='{accent_style}'>"
        f"<div class='ipl-label'>{html.escape(label)}</div>"
        f"<div class='ipl-value'>{html.escape(value)}</div>"
        f"{sub_html}</div>"
    )


def render_metric_card(
    label: str,
    value: str,
    sub: str = "",
    accent: str | None = None,
) -> None:
    """Render one metric card in the current column."""
    st.markdown(metric_card(label, value, sub, accent), unsafe_allow_html=True)


def team_header(team: str, subtitle: str = "") -> None:
    """Render a franchise-coloured header block."""
    color = team_color(team)
    text = _contrast_text(color)
    sub_html = (
        f"<span class='team-sub'>{html.escape(subtitle)}</span>"
        if subtitle
        else ""
    )
    st.markdown(
        f"<div class='team-header' style='background:{color};color:{text}'>"
        f"{html.escape(team)}{sub_html}</div>",
        unsafe_allow_html=True,
    )


def chip(text: str, kind: str = "neutral") -> str:
    """Return HTML for a green/red/neutral chip."""
    safe_kind = kind if kind in {"adv", "dis", "neutral"} else "neutral"
    return f"<span class='chip {safe_kind}'>{html.escape(text)}</span>"


def reliability_badge(tag: str) -> str:
    """Return HTML for a Reliable / Limited / No data badge."""
    css = {
        "Reliable": "reliable",
        "Limited": "limited",
        "No data": "nodata",
    }.get(tag, "nodata")
    return f"<span class='chip {css}'>{html.escape(tag)}</span>"


def chips_html(items: Iterable[str], kind: str) -> str:
    """Join chips into one HTML block."""
    return "".join(chip(item, kind) for item in items)


def form_chips(results: Iterable[str]) -> str:
    """Return W/L/NR chips for a recent-form strip."""
    chips = []
    for result in results:
        css = {"Won": "won", "Lost": "lost"}.get(result, "nr")
        short = {"Won": "W", "Lost": "L", "No result": "NR"}.get(result, "•")
        chips.append(
            f"<span class='ipl-form {css}' title='{html.escape(str(result))}'>"
            f"{short}</span>"
        )
    return "<div class='ipl-form-row'>" + "".join(chips) + "</div>"


def style_figure(fig: go.Figure, height: int = 320, title: str | None = None) -> go.Figure:
    """Apply mobile-friendly spacing and typography to a Plotly figure."""
    fig.update_layout(
        template="plotly_white",
        height=height,
        margin=dict(l=8, r=8, t=34 if title else 14, b=8),
        title=dict(text=title, x=0, xanchor="left", font=dict(size=13))
        if title
        else None,
        font=dict(size=11, color="#344054"),
        colorway=CHART_COLORS,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            x=0,
            font=dict(size=10),
        ),
        hoverlabel=dict(font_size=11),
        bargap=0.28,
        transition=dict(duration=250, easing="cubic-in-out"),
    )
    fig.update_xaxes(automargin=True, title_font_size=11, tickfont_size=10)
    fig.update_yaxes(automargin=True, title_font_size=11, tickfont_size=10)
    return fig


def show_figure(fig: go.Figure, height: int = 320, title: str | None = None) -> None:
    """Render a styled Plotly chart with a hidden mode bar."""
    st.plotly_chart(
        style_figure(fig, height=height, title=title),
        use_container_width=True,
        config=PLOTLY_CONFIG,
    )


def stat_grid(cards: Iterable[Mapping[str, str]], columns: int = 4) -> None:
    """Render a responsive row of metric cards."""
    items = list(cards)
    if not items:
        return
    cols = st.columns(min(columns, len(items)))
    for index, item in enumerate(items):
        with cols[index % len(cols)]:
            render_metric_card(
                str(item.get("label", "")),
                str(item.get("value", "—")),
                str(item.get("sub", "")),
                item.get("accent"),
            )
