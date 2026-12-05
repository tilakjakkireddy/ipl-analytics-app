"""Tests for the IPL data cleaning pipeline."""

from __future__ import annotations

import pandas as pd
import pytest

from src.clean_data import (
    clean_matches,
    standardize_team_names,
    standardize_venue_names,
)
from src.cleaning_rules import CANONICAL_TEAMS, CANONICAL_VENUES
from src.config import CLEAN_DATA_PATH


def test_standardize_team_names(sample_raw_df: pd.DataFrame) -> None:
    cleaned = standardize_team_names(sample_raw_df.copy())

    assert set(cleaned["batting_team"]) == {
        "Delhi Capitals",
        "Punjab Kings",
        "Rising Pune Supergiant",
    }
    assert set(cleaned["bowling_team"]) == {
        "Punjab Kings",
        "Royal Challengers Bengaluru",
        "Delhi Capitals",
    }


def test_standardize_venue_names(sample_raw_df: pd.DataFrame) -> None:
    cleaned = standardize_venue_names(sample_raw_df.copy())

    assert list(cleaned["venue"]) == [
        "Arun Jaitley Stadium",
        "M Chinnaswamy Stadium",
        "Rajiv Gandhi International Stadium",
    ]


def test_ball_is_kept_as_text(sample_raw_df: pd.DataFrame) -> None:
    cleaned = clean_matches(sample_raw_df)

    assert str(cleaned["ball"].dtype) == "string"
    row = cleaned.loc[cleaned["ball"] == "0.10"].iloc[0]
    assert row["over_number"] == 1
    assert row["delivery_in_over"] == 10


def test_nulls_and_dtypes_are_handled(sample_raw_df: pd.DataFrame) -> None:
    cleaned = clean_matches(sample_raw_df)

    assert not cleaned.isna().any().any()
    assert cleaned["start_date"].dtype == "datetime64[ns]"
    assert cleaned["non_boundary"].dtype == bool
    assert cleaned["wides"].dtype == "int64"
    assert cleaned["wicket_type"].dtype == "string"
    assert (cleaned["wicket_type"] == "none").sum() == 1


def test_derived_columns(sample_raw_df: pd.DataFrame) -> None:
    cleaned = clean_matches(sample_raw_df)

    wide = cleaned.loc[cleaned["ball"] == "0.1"].iloc[0]
    assert wide["total_runs"] == 2
    assert bool(wide["is_wide"])
    assert not bool(wide["is_wicket"])
    assert wide["season_year"] == 2008

    retired_hurt = cleaned.loc[cleaned["ball"] == "0.10"].iloc[0]
    assert retired_hurt["total_runs"] == 2
    assert bool(retired_hurt["is_no_ball"])
    assert not bool(retired_hurt["is_wicket"])

    super_over = cleaned.loc[cleaned["match_id"] == 2].iloc[0]
    assert bool(super_over["is_super_over"])
    assert bool(super_over["is_wicket"])
    assert super_over["total_runs"] == 6


def test_exact_duplicates_are_removed(sample_raw_df: pd.DataFrame) -> None:
    duplicated = pd.concat(
        [sample_raw_df, sample_raw_df.iloc[[0]]],
        ignore_index=True,
    )

    cleaned = clean_matches(duplicated)

    assert len(cleaned) == len(sample_raw_df)


def test_names_are_canonical(sample_raw_df: pd.DataFrame) -> None:
    cleaned = clean_matches(sample_raw_df)

    assert set(cleaned["batting_team"]) <= CANONICAL_TEAMS
    assert set(cleaned["bowling_team"]) <= CANONICAL_TEAMS
    assert set(cleaned["venue"]) <= CANONICAL_VENUES


@pytest.mark.skipif(
    not CLEAN_DATA_PATH.exists(),
    reason="Clean dataset has not been generated yet",
)
def test_clean_dataset_file_quality() -> None:
    df = pd.read_csv(
        CLEAN_DATA_PATH,
        dtype={"ball": "string", "actual_delivery": "string"},
        low_memory=False,
    )

    assert len(df) > 250_000
    assert df["match_id"].nunique() > 1_000
    assert not df.isna().any().any()
    assert set(df["batting_team"]) <= CANONICAL_TEAMS
    assert set(df["bowling_team"]) <= CANONICAL_TEAMS
    assert set(df["venue"]) <= CANONICAL_VENUES
    assert df.duplicated(["match_id", "innings", "ball"]).sum() == 0
    assert df["over_number"].between(1, 20).all()
