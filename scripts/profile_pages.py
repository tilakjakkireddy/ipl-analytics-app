"""Profile page load times and per-function timings for the CricLens app.

Uses AppTest for page-level cold/warm load times, and direct timing for the
heavy functions behind each page (queries in src.metrics / src.preview,
player_card, matchup dashboard, model load and prediction).

Usage:
    python -m scripts.profile_pages
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
from streamlit.testing.v1 import AppTest

import app.data as app_data
from src import preview, metrics
from src.train_model import load_model, MODEL_PATH
from src.model_data import build_chase_states, feature_columns
from src.prematch import build_elo_ratings

PAGES = [
    "match_preview",
    "team_analysis",
    "player_analysis",
    "player_compare",
    "matchups",
    "venue_analysis",
    "phase_analysis",
    "about",
    "win_predictor",
]


def _app_for(module_name: str, tmp_path: Path) -> AppTest:
    script = tmp_path / f"page_{module_name}.py"
    script.write_text(
        "import sys\n"
        "from pathlib import Path\n"
        f"ROOT = Path(r'{ROOT}')\n"
        "if str(ROOT) not in sys.path:\n"
        "    sys.path.insert(0, str(ROOT))\n"
        f"from app.views import {module_name}\n"
        f"{module_name}.render()\n",
        encoding="utf-8",
    )
    return AppTest.from_file(str(script), default_timeout=120)


def time_page_load(module_name: str, tmp_path: Path) -> tuple[float, float]:
    """Return (cold_load_s, warm_load_s) for a page module."""
    app = _app_for(module_name, tmp_path)
    # Cold load
    t0 = time.perf_counter()
    app.run()
    cold = time.perf_counter() - t0
    _check_app_ok(app, module_name, "cold")
    # Warm reload (same app object, st.cache_data should hit)
    t0 = time.perf_counter()
    app.run()
    warm = time.perf_counter() - t0
    _check_app_ok(app, module_name, "warm")
    return cold, warm


def _check_app_ok(app: AppTest, module_name: str, phase: str) -> None:
    exc = app.exception
    # AppTest returns an ElementList; it's truthy only when there's a real error.
    if exc is not None:
        try:
            if len(exc) > 0:
                raise RuntimeError(f"{module_name} {phase} raised: {exc}")
        except TypeError:
            if exc:
                raise RuntimeError(f"{module_name} {phase} raised: {exc}")


def time_function(label: str, fn, *args, **kwargs) -> float:
    t0 = time.perf_counter()
    fn(*args, **kwargs)
    return time.perf_counter() - t0


def main() -> None:
    import tempfile

    print("=" * 70)
    print("PAGE LOAD TIMINGS (cold first load vs warm reload)")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        results = []
        for module_name in PAGES:
            cold, warm = time_page_load(module_name, td_path)
            results.append((module_name, cold, warm))
            print(
                f"{module_name:22s} cold={cold:5.2f}s  warm={warm:5.2f}s"
            )

    print()
    print("=" * 70)
    print("PER-FUNCTION TIMINGS (cold, one-off)")
    print("=" * 70)

    # team_preview (the big one for match preview)
    t = time_function("team_preview(RCB, SRH, M Chinnaswamy)", app_data.team_preview,
                      "Royal Challengers Bengaluru", "Sunrisers Hyderabad",
                      "M Chinnaswamy Stadium")
    print(f"{'team_preview(RCB, SRH, Chinnaswamy)':45s} {t:5.2f}s")

    t = time_function("team_preview(RCB, SRH, All stadiums)", app_data.team_preview,
                      "Royal Challengers Bengaluru", "Sunrisers Hyderabad",
                      "All stadiums")
    print(f"{'team_preview(RCB, SRH, All)':45s} {t:5.2f}s")

    # likely_xi for both teams
    t = time_function("likely_xi(RCB)", app_data.likely_xi, "Royal Challengers Bengaluru")
    print(f"{'likely_xi(RCB)':45s} {t:5.2f}s")
    t = time_function("likely_xi(SRH)", app_data.likely_xi, "Sunrisers Hyderabad")
    print(f"{'likely_xi(SRH)':45s} {t:5.2f}s")

    # player_card for a few players (uncached first call)
    t = time_function("player_card(V Kohli)", app_data.player_card,
                      "V Kohli", "Royal Challengers Bengaluru", "Sunrisers Hyderabad",
                      "M Chinnaswamy Stadium")
    print(f"{'player_card(V Kohli)':45s} {t:5.2f}s")

    # key_matchups
    xi1 = ["V Kohli", "D Padikkal", "RM Patidar"]
    xi2 = ["Abhishek Sharma", "TM Head", "Ishan Kishan"]
    t = time_function("key_matchups(3x3)", app_data.key_matchups, xi1, xi2)
    print(f"{'key_matchups(3x3)':45s} {t:5.2f}s")

    # model load
    t = time_function("load_model()", load_model)
    print(f"{'load_model()':45s} {t:5.2f}s")

    # model prediction
    model = load_model()
    chase = build_chase_states()
    test = chase[chase["split"] == "test"]
    X = test[feature_columns()].head(100)
    t = time_function("model.predict_proba(100 rows)", model.predict_proba, X)
    print(f"{'model.predict_proba(100 rows)':45s} {t:5.2f}s")

    # elo ratings (full walk-forward)
    t = time_function("build_elo_ratings()", build_elo_ratings)
    print(f"{'build_elo_ratings()':45s} {t:5.2f}s")

    print()
    print("Done. Save these 'before' numbers in docs/performance.md.")


if __name__ == "__main__":
    main()
