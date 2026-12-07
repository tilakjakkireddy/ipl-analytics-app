"""Win Predictor page: live chase, historical replay, and pre-match estimate.

Builds on the Phase 5a models (``src.train_model`` and ``src.prematch``) and
the existing theme/components. No numbers are invented: the chase model is a
gradient booster trained on historical 2nd innings, and the pre-match estimate
is a transparent Elo-style rating reported with an honest confidence label.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import components, data, theme
from src import model_data, prematch
from src.config import ALL_STADIUMS_LABEL
from src.train_model import feature_columns, load_model

MODEL_DIR = Path(__file__).resolve().parents[2] / "models"
MAX_LEGAL_BALLS = 120
MAX_WICKETS = 10

DISCLAIMER = (
    "Statistical estimate from historical data (2008-2026). "
    "Learning and analysis only, not betting advice."
)


def _validate_inputs(
    target: int, current_score: int, overs_text: str, wickets_lost: int
) -> str | None:
    """Return a friendly error message for impossible inputs, else None."""
    try:
        balls = model_data.overs_to_balls(overs_text)
    except (ValueError, TypeError):
        return "Enter overs as a whole number or ``overs.balls`` (e.g. ``12.3``)."
    if target <= 0:
        return "Target must be greater than 0."
    if current_score < 0:
        return "Current score cannot be negative."
    if current_score > target:
        return "Current score cannot exceed the target."
    if balls < 0 or balls > MAX_LEGAL_BALLS:
        return f"Overs completed must be between 0.0 and 20.0."
    if balls == MAX_LEGAL_BALLS and current_score < target:
        return "The chase is complete (20 overs) but the target was not reached."
    if wickets_lost < 0 or wickets_lost > MAX_WICKETS:
        return "Wickets lost must be between 0 and 10."
    if balls == MAX_LEGAL_BALLS and wickets_lost < MAX_WICKETS and current_score < target:
        return None
    if wickets_lost == MAX_WICKETS and current_score < target:
        return "All out: the chase cannot continue."
    if target - current_score <= 0 and balls < MAX_LEGAL_BALLS:
        return "Target already reached: the chase is complete."
    return None


def _chase_features(
    target: int, current_score: int, balls_completed: int, wickets_lost: int
) -> dict[str, float]:
    """Compute the model feature vector for a live chase state."""
    runs_needed = target - current_score
    balls_left = MAX_LEGAL_BALLS - balls_completed
    wickets_in_hand = MAX_WICKETS - wickets_lost
    overs_completed = balls_completed / 6.0
    overs_left = balls_left / 6.0
    required_run_rate = runs_needed / max(overs_left, 0.1)
    current_run_rate = current_score / max(overs_completed, 0.1)
    # Runs in the last 12 balls are not known from a live input; estimate at
    # the current scoring rate over the last two overs.
    runs_last_12_balls = current_run_rate * 2.0
    return {
        "runs_needed": float(runs_needed),
        "balls_left": float(balls_left),
        "wickets_in_hand": float(wickets_in_hand),
        "required_run_rate": float(required_run_rate),
        "current_run_rate": float(current_run_rate),
        "target": float(target),
        "runs_last_12_balls": float(runs_last_12_balls),
    }


def _what_drives(features: dict[str, float], chase_win_pct: float) -> str:
    """Plain-language explanation of what drives the win probability."""
    runs_needed = features["runs_needed"]
    balls_left = features["balls_left"]
    wickets_in_hand = features["wickets_in_hand"]
    rrr = features["required_run_rate"]
    crr = features["current_run_rate"]
    parts: list[str] = []
    if balls_left <= 0:
        return "Chase complete: the result is decided."
    if runs_needed <= 0:
        return "Target reached: the chasing team has won."
    if rrr > crr * 1.5:
        parts.append(
            f"the required rate ({rrr:.1f}) is well above the current rate "
            f"({crr:.1f}), so the chasing side must accelerate"
        )
    elif rrr > crr:
        parts.append(
            f"the required rate ({rrr:.1f}) is above the current rate ({crr:.1f})"
        )
    else:
        parts.append(
            f"the current rate ({crr:.1f}) covers the required rate ({rrr:.1f})"
        )
    if wickets_in_hand <= 3:
        parts.append(
            f"only {int(wickets_in_hand)} wicket(s) in hand, so there is little "
            "room for error"
        )
    elif wickets_in_hand <= 6:
        parts.append(f"{int(wickets_in_hand)} wickets in hand")
    else:
        parts.append(f"{int(wickets_in_hand)} wickets in hand, a comfortable buffer")
    if runs_needed / max(balls_left, 1) > 1.5:
        parts.append("a steep runs-per-ball requirement")
    return " and ".join(parts) + "."


@st.cache_resource(show_spinner=False)
def _cached_model():
    """Load the chase model once for the whole session."""
    return load_model()


def _predict_chase_win(model, features: dict[str, float]) -> float:
    """Return the chasing team's win probability in [0, 1]."""
    X = pd.DataFrame([features], columns=feature_columns())
    proba = float(model.predict_proba(X)[:, 1][0])
    return min(1.0, max(0.0, proba))


def _probability_bar(chase_pct: float) -> None:
    """Render an animated probability bar for both teams."""
    defend_pct = 100.0 - chase_pct
    # st.progress fills left-to-right; we show both sides in one row.
    left, middle, right = st.columns([1, 0.12, 1])
    with left:
        st.progress(
            defend_pct / 100.0,
            text=f"Defending team wins · {defend_pct:.0f}%",
        )
    with middle:
        st.markdown(
            "<div style='display:flex;align-items:center;justify-content:center;"
            "font-weight:700;color:#667085;font-size:0.9rem'>VS</div>",
            unsafe_allow_html=True,
        )
    with right:
        st.progress(
            chase_pct / 100.0,
            text=f"Chasing team wins · {chase_pct:.0f}%",
        )


def _live_chase_tab(model) -> None:
    """Live chase: manual inputs, probability bar, what-if controls."""
    st.markdown("#### Live chase")
    st.caption(
        "Enter the state of an in-progress chase. Probability is the chance the "
        "chasing team wins, from the historical model."
    )

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        batting_team = st.selectbox(
            "Batting (chasing) team",
            data.active_team_names(),
            key="wp_batting_team",
        )
    with col2:
        bowling_team = st.selectbox(
            "Bowling (defending) team",
            [t for t in data.active_team_names() if t != batting_team],
            key="wp_bowling_team",
        )
    with col3:
        target = st.number_input(
            "Target", min_value=1, max_value=400, value=180, step=1,
            key="wp_target",
        )
    with col4:
        current_score = st.number_input(
            "Current score", min_value=0, max_value=int(target), value=90,
            key="wp_score",
        )

    col5, col6, col7 = st.columns(3)
    with col5:
        overs_text = st.text_input(
            "Overs completed (e.g. 12.3)", value="10.0", key="wp_overs",
        )
    with col6:
        wickets_lost = st.number_input(
            "Wickets lost", min_value=0, max_value=10, value=2, step=1,
            key="wp_wickets",
        )
    with col7:
        st.write("")
        st.write("")
        compute = st.button("Calculate", key="wp_calculate", type="primary")

    error = _validate_inputs(target, current_score, overs_text, wickets_lost)
    if error:
        st.error(error)
        return

    balls_completed = model_data.overs_to_balls(overs_text)
    features = _chase_features(target, current_score, balls_completed, wickets_lost)
    chase_pct = _predict_chase_win(model, features) * 100.0

    st.divider()
    _probability_bar(chase_pct)

    # Key metrics.
    runs_needed = int(features["runs_needed"])
    balls_left = int(features["balls_left"])
    wickets_in_hand = int(features["wickets_in_hand"])
    rrr = features["required_run_rate"]
    crr = features["current_run_rate"]
    m1, m2, m3, m4 = st.columns(4)
    theme.render_metric_card("Runs needed", str(runs_needed), "off the chase", "#E23744")
    theme.render_metric_card("Balls left", str(balls_left), f"{MAX_LEGAL_BALLS - balls_completed} total", "#2563EB")
    theme.render_metric_card("Wickets in hand", str(wickets_in_hand), f"{wickets_lost} lost", "#F59E0B")
    theme.render_metric_card("Required RR", f"{rrr:.2f}", "runs per over", "#B42318")
    theme.render_metric_card("Current RR", f"{crr:.2f}", f"{current_score} / {model_data.balls_to_overs(balls_completed)}", "#16A34A")

    st.markdown("#### What drives this number")
    st.info(_what_drives(features, chase_pct))

    st.markdown("#### What-if")
    st.caption("Adjust the chase state and see how the probability moves.")
    wcol1, wcol2, wcol3 = st.columns(3)
    with wcol1:
        if st.button("+ 20 runs", key="wp_add20"):
            st.session_state["wp_score"] = min(target, current_score + 20)
            st.session_state["wp_rerun"] = True
    with wcol2:
        if st.button("Lose a wicket", key="wp_losewicket"):
            st.session_state["wp_wickets"] = min(10, wickets_lost + 1)
            st.session_state["wp_rerun"] = True
    with wcol3:
        if st.button("Reset", key="wp_reset"):
            st.session_state["wp_score"] = current_score
            st.session_state["wp_wickets"] = wickets_lost
            st.session_state["wp_rerun"] = True

    if st.session_state.get("wp_rerun"):
        st.session_state["wp_rerun"] = False
        st.rerun()


def _historical_replay_tab() -> None:
    """Historical replay: win-probability curve over a past chase."""
    st.markdown("#### Historical replay")
    st.caption(
        "Pick a past match and trace the chasing team's win probability ball by "
        "ball, with wickets marked on the curve."
    )

    db_path = model_data.DB_PATH
    conn = sqlite3.connect(db_path)
    try:
        matches = pd.read_sql_query(
            """
            SELECT m.match_id, m.season_year, m.date, m.venue, m.team1, m.team2,
                   m.winner, d.target
            FROM matches m
            JOIN (
                SELECT match_id, SUM(total_runs) AS target
                FROM deliveries
                WHERE innings = 1 AND is_super_over = 0
                GROUP BY match_id
            ) d ON d.match_id = m.match_id
            WHERE m.result_type = 'normal'
            ORDER BY m.date DESC
            LIMIT 200
            """,
            conn,
        )
    finally:
        conn.close()

    if matches.empty:
        components.friendly_empty("No past matches available.")
        return

    match_options = [
        f"{row['team1']} vs {row['team2']} · {int(row['season_year'])} · {row['venue']}"
        for _, row in matches.iterrows()
    ]
    selected = st.selectbox(
        "Match", match_options, index=0, key="wp_replay_match",
    )
    match_id = int(matches.iloc[match_options.index(selected)]["match_id"])

    chase = model_data.get_match_chase_states(match_id)
    if chase.empty:
        components.friendly_empty("No chase data for this match.")
        return

    model = load_model()
    feat = chase[feature_columns()].copy()
    probs = model.predict_proba(feat)[:, 1] * 100.0
    chase = chase.copy()
    chase["win_pct"] = probs

    # Actual outcome.
    row = matches[matches["match_id"] == match_id].iloc[0]
    chasing_team = row["team2"]  # innings 2 is team2 batting
    chasing_won = str(row["winner"]) == chasing_team

    st.divider()
    colA, colB = st.columns(2)
    with colA:
        theme.render_metric_card(
            "Chasing team", str(chasing_team), f"target {int(row['target'])}", theme.team_color(chasing_team)
        )
    with colB:
        outcome = "Won" if chasing_won else "Lost"
        accent = "#0F7A3D" if chasing_won else "#B42318"
        theme.render_metric_card("Result", outcome, f"{'target reached' if chasing_won else 'fell short'}", accent)

    # Win-probability curve.
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=chase["over_number"] + chase["delivery_in_over"] / 10.0,
            y=chase["win_pct"],
            mode="lines",
            name="Chasing team win %",
            line=dict(color="#2563EB", width=2),
        )
    )
    # Mark wickets.
    wickets = chase[chase["is_wicket"] == 1] if "is_wicket" in chase.columns else chase.iloc[0:0]
    if not wickets.empty:
        fig.add_trace(
            go.Scatter(
                x=wickets["over_number"] + wickets["delivery_in_over"] / 10.0,
                y=wickets["win_pct"],
                mode="markers",
                name="Wicket",
                marker=dict(color="#B42318", symbol="x", size=8),
            )
        )
    fig.add_hline(y=50, line_dash="dot", line_color="#667085", annotation_text="50%", annotation_position="bottom right")
    fig.update_layout(
        yaxis=dict(title="Chasing team win %", range=[0, 100]),
        xaxis=dict(title="Over"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
    )
    theme.show_figure(fig, height=360, title="Win probability over the chase")

    # Final-state summary.
    last = chase.iloc[-1]
    theme.render_metric_card(
        "Final win %", f"{last['win_pct']:.0f}%", "at the last ball", "#64748B"
    )


def _prematch_tab() -> None:
    """Pre-match: Elo-style estimate with confidence label."""
    st.markdown("#### Pre-match estimate")
    st.caption(
        "Elo-style team rating updated strictly from past results, plus a small "
        "home-venue effect. No future leakage."
    )

    col1, col2 = st.columns(2)
    with col1:
        team1 = st.selectbox("Team 1", data.active_team_names(), key="wp_t1")
    with col2:
        team2 = st.selectbox(
            "Team 2", [t for t in data.active_team_names() if t != team1], key="wp_t2",
        )
    venue = st.selectbox(
        "Venue", data.venue_options(include_all_stadiums=True), key="wp_venue",
    )

    st.divider()
    frame = prematch.build_elo_ratings()
    latest = frame.iloc[-1]
    ratings = {
        str(r["team1"]): float(r["team1_rating_pre"]) for _, r in frame.iterrows()
    }
    # Use the most recent pre-match rating for each team (last time they appear).
    r1 = ratings.get(team1, prematch.START_RATING)
    r2 = ratings.get(team2, prematch.START_RATING)

    city = None
    if venue != ALL_STADIUMS_LABEL:
        conn = sqlite3.connect(model_data.DB_PATH)
        try:
            city_row = conn.execute(
                "SELECT city FROM venues WHERE venue = ?", (venue,)
            ).fetchone()
            city = city_row[0] if city_row else None
        finally:
            conn.close()

    home1 = prematch._is_home(team1, city)
    home2 = prematch._is_home(team2, city)
    adj1 = r1 + (prematch.HOME_BONUS if home1 else 0.0)
    adj2 = r2 + (prematch.HOME_BONUS if home2 else 0.0)
    win_prob = 1.0 / (1.0 + 10.0 ** ((adj2 - adj1) / 400.0))

    m1, m2, m3 = st.columns(3)
    theme.render_metric_card(
        f"{team1} win chance", f"{win_prob * 100:.1f}%", "pre-match estimate", theme.team_color(team1)
    )
    theme.render_metric_card(
        f"{team2} win chance", f"{(1 - win_prob) * 100:.1f}%", "pre-match estimate", theme.team_color(team2)
    )
    conf = "Low confidence"
    theme.render_metric_card(
        "Confidence", conf, "Elo vs baseline on 2025-26", "#667085"
    )

    st.info(
        "On recent seasons (2025-26) this Elo estimate does not beat a coin flip "
        "or the trivial 'pick the higher-rated team' baseline (ROC-AUC below "
        "random). Treat it as a rough starting point, not a prediction."
    )
    if home1 or home2:
        home_team = team1 if home1 else team2
        st.caption(f"{home_team} has a small home-venue effect included.")


def render() -> None:
    """Render the Win Predictor page."""
    theme.page_header(
        "📈 Win Predictor",
        "Chase win probability from historical IPL data (2008-2026).",
    )
    model = _cached_model()

    tab_live, tab_replay, tab_prematch = st.tabs(
        ["Live chase", "Historical replay", "Pre-match"]
    )
    with tab_live:
        _live_chase_tab(model)
    with tab_replay:
        _historical_replay_tab()
    with tab_prematch:
        _prematch_tab()

    st.divider()
    theme.disclaimer(DISCLAIMER)
