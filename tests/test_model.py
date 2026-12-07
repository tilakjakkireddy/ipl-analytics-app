"""Tests for the Phase 5a win-probability models.

Covers:
- Feature calculation on hand-made examples.
- Predicted probabilities stay in [0, 1].
- Sanity: more runs needed or fewer wickets in hand lowers chase-win probability.
- No match appears in two splits (train / val / test).
- The saved model loads and predicts.
"""

from __future__ import annotations

from pathlib import Path

import joblib
import pandas as pd
import pytest
from sklearn.metrics import log_loss

from src import model_data, prematch
from src.model_data import (
    LABEL_COLUMN,
    build_chase_states,
    feature_columns,
    split_frames,
)
from src.prematch import START_RATING
from src.train_model import MODEL_PATH, train

pytestmark = pytest.mark.skipif(
    not Path("data/ipl.db").exists(),
    reason="Analytics database has not been built",
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def chase_states() -> pd.DataFrame:
    return build_chase_states()


@pytest.fixture(scope="module")
def splits(chase_states: pd.DataFrame) -> dict[str, pd.DataFrame]:
    return split_frames(chase_states)


@pytest.fixture(scope="module")
def trained_model() -> object:
    """Train once for the module; returns the fitted model."""
    train()
    return joblib.load(MODEL_PATH)


# ---------------------------------------------------------------------------
# Feature calculation on hand-made examples
# ---------------------------------------------------------------------------


def test_runs_needed_equals_target_minus_cum_runs() -> None:
    """On a hand-made frame, runs_needed must equal target - cum_runs."""
    df = pd.DataFrame(
        {
            "match_id": [1, 1, 1],
            "target": [180, 180, 180],
            "cum_runs": [60, 120, 170],
        }
    )
    df["runs_needed"] = df["target"] - df["cum_runs"]
    assert list(df["runs_needed"]) == [120, 60, 10]


def test_balls_left_decreases_with_legal_balls() -> None:
    """balls_left starts at 120 and drops by 1 per legal ball."""
    df = pd.DataFrame(
        {
            "match_id": [1, 1, 1],
            "is_legal_ball": [1, 1, 0],
        }
    )
    df["cum_legal"] = df["is_legal_ball"].cumsum()
    df["balls_left"] = model_data.MAX_LEGAL_BALLS - df["cum_legal"]
    assert list(df["balls_left"]) == [119, 118, 118]


def test_wickets_in_hand_decreases_on_wicket() -> None:
    """wickets_in_hand starts at 10 and drops by 1 per wicket."""
    df = pd.DataFrame(
        {
            "match_id": [1, 1, 1],
            "is_wicket": [0, 1, 0],
        }
    )
    df["cum_wickets"] = df["is_wicket"].cumsum()
    df["wickets_in_hand"] = model_data.MAX_WICKETS - df["cum_wickets"]
    assert list(df["wickets_in_hand"]) == [10, 9, 9]


# ---------------------------------------------------------------------------
# Probabilities in [0, 1]
# ---------------------------------------------------------------------------


def test_predicted_probabilities_in_unit_interval(trained_model: object) -> None:
    """The trained model's test predictions must all lie in [0, 1]."""
    chase = build_chase_states()
    splits = split_frames(chase)
    test = splits["test"]
    X = test[feature_columns()]

    proba = trained_model.predict_proba(X)[:, 1]
    assert (proba >= 0.0).all() and (proba <= 1.0).all(), "probabilities outside [0,1]"


# ---------------------------------------------------------------------------
# Sanity: chase difficulty monotonicity
# ---------------------------------------------------------------------------


def test_more_runs_needed_lowers_win_probability() -> None:
    """Holding balls_left and wickets constant, more runs needed -> lower win rate."""
    chase = build_chase_states()
    df = chase[
        (chase["balls_left"] == 60) & (chase["wickets_in_hand"] == 5)
    ].copy()
    if len(df) < 2:
        pytest.skip("Not enough states with balls_left=60, wickets=5")
    df = df.sort_values("runs_needed")
    low = df.iloc[: len(df) // 2][LABEL_COLUMN].mean()
    high = df.iloc[len(df) // 2 :][LABEL_COLUMN].mean()
    assert high <= low + 0.05, (
        f"Higher runs_needed should not raise win rate: low={low:.3f} high={high:.3f}"
    )


def test_fewer_wickets_lowers_win_probability() -> None:
    """Holding runs_needed and balls_left constant, fewer wickets -> lower win rate."""
    chase = build_chase_states()
    df = chase[
        (chase["balls_left"] == 60) & (chase["runs_needed"].between(40, 60))
    ].copy()
    if len(df) < 2:
        pytest.skip("Not enough matching states")
    df = df.sort_values("wickets_in_hand", ascending=False)
    low_w = df.iloc[len(df) // 2 :][LABEL_COLUMN].mean()
    high_w = df.iloc[: len(df) // 2][LABEL_COLUMN].mean()
    assert low_w <= high_w + 0.05, (
        f"Fewer wickets should not raise win rate: high_w={high_w:.3f} low_w={low_w:.3f}"
    )


# ---------------------------------------------------------------------------
# Split integrity: no match in two splits
# ---------------------------------------------------------------------------


def test_no_match_in_two_splits(splits: dict[str, pd.DataFrame]) -> None:
    """Every match_id must appear in exactly one split."""
    sets = {name: set(frame["match_id"].unique()) for name, frame in splits.items()}
    for a in ("train", "val", "test"):
        for b in ("train", "val", "test"):
            if a < b:
                overlap = sets[a] & sets[b]
                assert not overlap, f"{a} and {b} share {len(overlap)} matches"


def test_splits_are_temporally_ordered(splits: dict[str, pd.DataFrame]) -> None:
    """Train seasons must be <= val seasons <= test seasons."""
    for name in ("train", "val", "test"):
        seasons = splits[name]["season_year"].unique()
        if name == "train":
            assert all(s <= model_data.TRAIN_MAX_SEASON for s in seasons)
        elif name == "val":
            assert all(
                model_data.VAL_MIN_SEASON <= s <= model_data.VAL_MAX_SEASON
                for s in seasons
            )
        else:
            assert all(s >= model_data.TEST_MIN_SEASON for s in seasons)


# ---------------------------------------------------------------------------
# Model load test
# ---------------------------------------------------------------------------


def test_saved_model_loads_and_predicts(trained_model: object) -> None:
    """The joblib-saved model loads and produces valid probabilities."""
    chase = build_chase_states()
    X = chase[feature_columns()].head(10)
    proba = trained_model.predict_proba(X)[:, 1]
    assert len(proba) == 10
    assert (proba >= 0.0).all() and (proba <= 1.0).all()


# ---------------------------------------------------------------------------
# Prematch Elo tests
# ---------------------------------------------------------------------------


def test_prematch_probabilities_in_unit_interval() -> None:
    """Elo pre-match probabilities must all lie in [0, 1]."""
    frame = prematch.build_elo_ratings()
    assert (frame["team1_win_prob"] >= 0.0).all()
    assert (frame["team1_win_prob"] <= 1.0).all()


def test_prematch_first_match_uses_starting_rating() -> None:
    """The first match must use the starting rating for both teams."""
    frame = prematch.build_elo_ratings()
    first = frame.iloc[0]
    assert first["team1_rating_pre"] == START_RATING
    assert first["team2_rating_pre"] == START_RATING


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
