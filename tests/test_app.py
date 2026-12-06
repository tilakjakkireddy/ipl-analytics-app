"""Smoke tests for every Streamlit page using streamlit.testing.v1.AppTest."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = "app/streamlit_app.py"
ROOT = Path(__file__).resolve().parents[1]

PAGE_MODULES = [
    "match_preview",
    "team_analysis",
    "player_analysis",
    "player_compare",
    "matchups",
    "venue_analysis",
    "phase_analysis",
    "about",
]


def _app_for(module_name: str, tmp_path: Path) -> AppTest:
    """Create a tiny UTF-8 wrapper that imports and runs one page renderer."""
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


def _selectbox_by_key(app: AppTest, key: str):
    for widget in app.selectbox:
        if widget.key == key:
            return widget
    raise AssertionError(f"Selectbox with key {key!r} not found")


@pytest.mark.parametrize("module_name", PAGE_MODULES)
def test_every_page_loads_without_exception(module_name: str, tmp_path: Path) -> None:
    app = _app_for(module_name, tmp_path)
    app.run()
    assert not app.exception, f"{module_name} raised: {app.exception}"


def test_navigation_entrypoint_loads_default_page() -> None:
    app = AppTest.from_file(APP, default_timeout=120)
    app.run()
    assert not app.exception, f"Navigation entrypoint raised: {app.exception}"
    assert any("Match Preview" in title.value for title in app.title)


def test_match_preview_rcb_vs_srh_loads_cards_and_matchups(tmp_path: Path) -> None:
    app = _app_for("match_preview", tmp_path)
    app.run()
    assert not app.exception

    _selectbox_by_key(app, "preview_team1").set_value("Royal Challengers Bengaluru")
    _selectbox_by_key(app, "preview_team2").set_value("Sunrisers Hyderabad")
    _selectbox_by_key(app, "preview_venue").set_value("M Chinnaswamy Stadium")
    app.run()

    assert not app.exception, f"RCB vs SRH raised: {app.exception}"
    titles = [item.value for item in app.title]
    assert any("Match Preview" in title for title in titles)
    # 22 expandable player cards plus any page-level expanders.
    assert len(app.expander) >= 22
    # Key matchups table should be present.
    assert len(app.dataframe) >= 1
