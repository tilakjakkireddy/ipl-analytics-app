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
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import components, data, theme
from app.sidebar import get_filters
from src import model_data
from src.config import ALL_STADIUMS_LABEL
from src.train_model import METADATA_PATH, MODEL_PATH, feature_columns

MODEL_DIR = Path(__file__).resolve().parents[2] / "models"
MODEL_PATH = MODEL_DIR / "chase_win_probability.joblib"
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
    """Load the chase model once for the whole session.

    Returns a tuple ``(model, error_message)``. If the model file is missing or
    the sklearn version differs, ``error_message`` is set and the page shows a
    friendly message instead of crashing.
    """
    import sklearn

    if not MODEL_PATH.exists():
        return None, (
            "Chase model not found. Run ``python -m src.train_model`` to train "
            "it first."
        )
    try:
        metadata_path = METADATA_PATH
        import json

        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        saved_version = metadata.get("sklearn_version", "")
        if saved_version and saved_version != sklearn.__version__:
            return None, (
                f"Model was trained with scikit-learn {saved_version}, but this "
                f"environment has {sklearn.__version__}. Re-run "
                "``python -m src.train_model`` to rebuild."
            )
    except (ValueError, KeyError, OSError) as error:
        return None, f"Could not read model metadata: {error}"
    return joblib.load(MODEL_PATH), None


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


def _historical_replay_tab(model) -> None:
    """Historical replay: win-probability curve over a past chase."""
    st.markdown("#### Historical replay")
    st.caption(
        "Pick a past match and trace the chasing team's win probability ball by "
        "ball, with wickets marked on the curve."
    )

    db_path = model_data.APP_DATA_PATH
    conn = sqlite3.connect(db_path)
    try:
        matches = pd.read_sql_query(
            """
            SELECT m.match_id, m.season_year, m.date, v.venue,
                   t1.team_name AS team1, t2.team_name AS team2,
                   w.team_name AS winner, d.target
            FROM matches m
            JOIN venues v ON v.venue_id = m.venue_id
            JOIN teams t1 ON t1.team_id = m.team1_id
            JOIN teams t2 ON t2.team_id = m.team2_id
            LEFT JOIN teams w ON w.team_id = m.winner_id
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
    """Pre-match: historical context only (Elo not predictive in recent seasons).

    Shows head-to-head, recent form, and venue numbers from the preview engine.
    No win percentage is shown because the Elo model does not beat a coin flip
    meaningfully on recent seasons (see docs/model_card.md).
    """
    st.markdown("#### Pre-match estimate")
    st.caption(
        "Head-to-head, recent form, and venue numbers from the preview engine. "
        "Pre-match outcomes are hard to predict; this is historical context only."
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

    # Build the preview to get H2H, form, and venue numbers.
    all_stadiums = venue == ALL_STADIUMS_LABEL
    venue_arg = None if all_stadiums else venue
    try:
        preview_result = data.team_preview(team1, team2, venue_arg)
    except Exception:
        preview_result = {}

    if preview_result.get("message"):
        st.warning(str(preview_result["message"]))
        return

    # Head-to-head cards.
    overall = preview_result.get("head_to_head_overall", {}) or {}
    at_venue = preview_result.get("head_to_head_at_venue")

    overall_summary = overall.get("summary", {})
    overall_matches = int(overall_summary.get("matches") or 0)
    overall_wins1 = int(overall_summary.get("wins_team1") or 0)
    overall_wins2 = int(overall_summary.get("wins_team2") or 0)
    overall_nr = int(overall_summary.get("no_results") or 0)

    st.markdown("### Head-to-head")
    hcol1, hcol2 = st.columns(2)
    with hcol1:
        theme.render_metric_card(
            "Overall matches", str(overall_matches), "all venues", "#2563EB",
        )
        if overall_matches > 0:
            theme.render_metric_card(
                f"{team1} wins",
                str(overall_wins1),
                f"{100.0 * overall_wins1 / max(overall_matches, 1):.1f}%",
                theme.team_color(team1),
            )
            theme.render_metric_card(
                f"{team2} wins",
                str(overall_wins2),
                f"{100.0 * overall_wins2 / max(overall_matches, 1):.1f}%",
                theme.team_color(team2),
            )
            if overall_nr:
                theme.render_metric_card(
                    "No result", str(overall_nr), "excluded from win %", "#667085",
                )

    # At-venue H2H.
    if at_venue and not all_stadiums:
        venue_summary = at_venue.get("summary", {})
        venue_matches = int(venue_summary.get("matches") or 0)
        venue_wins1 = int(venue_summary.get("wins_team1") or 0)
        venue_wins2 = int(venue_summary.get("wins_team2") or 0)
        venue_nr = int(venue_summary.get("no_results") or 0)
        venue_name = preview_result.get("venue", venue)
        with hcol2:
            theme.render_metric_card(
                f"At {venue_name}", str(venue_matches), "head-to-head", "#16A34A",
            )
            if venue_matches > 0:
                theme.render_metric_card(
                    f"{team1} wins",
                    str(venue_wins1),
                    f"{100.0 * venue_wins1 / max(venue_matches, 1):.1f}%",
                    theme.team_color(team1),
                )
                theme.render_metric_card(
                    f"{team2} wins",
                    str(venue_wins2),
                    f"{100.0 * venue_wins2 / max(venue_matches, 1):.1f}%",
                    theme.team_color(team2),
                )
                if venue_nr:
                    theme.render_metric_card(
                        "No result", str(venue_nr), "at this venue", "#667085",
                    )
            elif venue_matches == 0:
                st.info(
                    f"{team1} and {team2} have not met at {venue_name}. "
                    "Showing overall head-to-head instead."
                )

    # Recent form.
    st.markdown("### Recent form (last 5 matches, all venues)")
    recent_form = preview_result.get("recent_form", {})
    fcol1, fcol2 = st.columns(2)
    with fcol1:
        team1_form = recent_form.get(team1, pd.DataFrame())
        if isinstance(team1_form, pd.DataFrame) and not team1_form.empty:
            from app.components import recent_form_block
            recent_form_block(team1, team1_form, theme.team_color(team1))
        else:
            st.caption(f"{team1}: no recent form data.")
    with fcol2:
        team2_form = recent_form.get(team2, pd.DataFrame())
        if isinstance(team2_form, pd.DataFrame) and not team2_form.empty:
            from app.components import recent_form_block
            recent_form_block(team2, team2_form, theme.team_color(team2))
        else:
            st.caption(f"{team2}: no recent form data.")

    # Venue numbers.
    if not all_stadiums:
        st.markdown("### Venue numbers")
        venue_stats = preview_result.get("venue_stats", {})
        if venue_stats:
            vcol1, vcol2, vcol3 = st.columns(3)
            with vcol1:
                theme.render_metric_card(
                    "Avg 1st innings",
                    components.fmt(venue_stats.get("avg_first_innings"), 1),
                    "at this venue", "#2563EB",
                )
            with vcol2:
                theme.render_metric_card(
                    "Avg 2nd innings",
                    components.fmt(venue_stats.get("avg_second_innings"), 1),
                    "at this venue", "#16A34A",
                )
            with vcol3:
                chase_pct = venue_stats.get("chase_win_pct")
                theme.render_metric_card(
                    "Chase win %",
                    components.fmt(chase_pct, 1, "%"),
                    f"{int(venue_stats.get('chases') or 0)} chases", "#F59E0B",
                )
        else:
            st.caption("No venue statistics available.")

    # Honest disclaimer about Elo.
    st.info(
        "Pre-match outcomes are hard to predict; this is historical context only. "
        "The Elo-style rating does not beat a coin flip on recent seasons "
        "(2020-2026), so no win percentage is shown."
    )



def render() -> None:
    """Render the Win Predictor page."""
    get_filters()
    model_data.warm_cache()
    theme.page_header(
        "📈 Win Predictor",
        "Chase win probability from historical IPL data (2008-2026).",
    )
    model, model_error = _cached_model()

    if model_error:
        st.error(model_error)
        st.info(
            "The Win Predictor page needs the trained chase model. "
            "Run ``python -m src.train_model`` to train it, then refresh the page."
        )
        st.divider()
        theme.disclaimer(DISCLAIMER)
        return

    tab_live, tab_replay, tab_prematch = st.tabs(
        ["Live chase", "Historical replay", "Pre-match"]
    )
    with tab_live:
        _live_chase_tab(model)
    with tab_replay:
        _historical_replay_tab(model)
    with tab_prematch:
        _prematch_tab()

    st.divider()
    theme.disclaimer(DISCLAIMER)
