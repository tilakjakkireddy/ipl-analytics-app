"""Tests for the match-preview engine."""

from __future__ import annotations

import sqlite3
import time

import pandas as pd
import pytest

from src import config, preview
from src.cleaning_rules import NON_BOWLER_DISMISSALS
from src.config import APP_DATA_PATH

pytestmark = pytest.mark.skipif(
    not APP_DATA_PATH.exists(),
    reason="App database has not been built",
)

RCB = "Royal Challengers Bengaluru"
SRH = "Sunrisers Hyderabad"
VENUE = "M Chinnaswamy Stadium"


def _scalar(sql: str, params: tuple[object, ...] = ()) -> object:
    """Run a one-value SQL query against the app database."""
    connection = sqlite3.connect(APP_DATA_PATH)
    try:
        return connection.execute(sql, params).fetchone()[0]
    finally:
        connection.close()


def _row(sql: str, params: tuple[object, ...] = ()) -> tuple[object, ...]:
    """Run a query and return the first row."""
    connection = sqlite3.connect(APP_DATA_PATH)
    try:
        return connection.execute(sql, params).fetchone()
    finally:
        connection.close()


def _matchup_sql(batter: str, bowler: str) -> tuple[int, int, int]:
    """Recompute one batter-bowler pair directly from deliveries."""
    placeholders = ",".join("?" for _ in NON_BOWLER_DISMISSALS)
    row = _row(
        f"""
        SELECT
            SUM(CASE WHEN d.is_wide = 0 THEN 1 ELSE 0 END) AS balls,
            SUM(d.runs_off_bat) AS runs,
            SUM(
                CASE
                    WHEN d.is_wicket = 1
                     AND d.dismissed_player_id = d.batter_id
                     AND wt.wicket_type NOT IN ({placeholders})
                    THEN 1 ELSE 0
                END
            ) AS dismissals
        FROM deliveries d
        JOIN players bp ON bp.player_id = d.batter_id
        JOIN players bw ON bw.player_id = d.bowler_id
        LEFT JOIN wicket_types wt ON wt.wicket_type_id = d.wicket_type_id
        WHERE bp.player_name = ? AND bw.player_name = ?
        """,
        (*NON_BOWLER_DISMISSALS, batter, bowler),
    )
    return int(row[0]), int(row[1]), int(row[2])


def test_active_teams_are_from_the_latest_season() -> None:
    teams = preview.active_teams()

    assert len(teams) == 10
    assert {RCB, SRH} <= set(teams["team"])
    assert int(teams["matches"].sum()) == 2 * 74


@pytest.mark.parametrize("team", [RCB, SRH])
def test_likely_xi_has_11_unique_players(team: str) -> None:
    result = preview.likely_xi(team)
    xi = result["xi"]

    assert result["message"] is None
    assert len(xi) == 11
    assert xi["player"].is_unique
    assert result["batting_options"] >= 6
    assert result["bowling_options"] >= 5

    season = result["season"]
    seasons = [season - offset for offset in range(config.PREVIEW_POOL_SEASONS)]
    placeholders = ",".join("?" for _ in seasons)
    connection = sqlite3.connect(APP_DATA_PATH)
    try:
        played = {
            row[0]
            for row in connection.execute(
                f"""
                SELECT DISTINCT p.player_name
                FROM agg_player_match a
                JOIN players p ON p.player_id = a.player_id
                JOIN teams t ON t.team_id = a.team_id
                WHERE t.team_name = ? AND a.season_year IN ({placeholders})
                """,
                (team, *seasons),
            )
        }
    finally:
        connection.close()

    assert set(xi["player"]) <= played


@pytest.mark.parametrize(
    ("batter", "bowler"),
    [
        ("V Kohli", "RA Jadeja"),
        ("RG Sharma", "SP Narine"),
        ("KL Rahul", "JJ Bumrah"),
    ],
)
def test_matchup_totals_equal_sql(batter: str, bowler: str) -> None:
    expected_balls, expected_runs, expected_dismissals = _matchup_sql(batter, bowler)
    matrix = preview.matchup_matrix([batter], [bowler])
    row = matrix[
        (matrix["direction"] == "A batting vs B bowling")
        & (matrix["batter"] == batter)
        & (matrix["bowler"] == bowler)
    ]

    assert len(row) == 1
    assert int(row.iloc[0]["balls"]) == expected_balls
    assert int(row.iloc[0]["runs"]) == expected_runs
    assert int(row.iloc[0]["dismissals"]) == expected_dismissals


def test_no_division_by_zero() -> None:
    no_data = preview.player_at_venue("Nobody", VENUE)

    assert no_data["batting"]["strike_rate"] is None
    assert no_data["batting"]["batting_average"] is None
    assert no_data["bowling"]["economy"] is None
    assert no_data["batting"]["reliability"] == preview.NO_DATA
    assert no_data["message"] == preview.NO_DATA

    matrix = preview.matchup_matrix(["Nobody"], ["V Kohli"])
    assert matrix.empty or matrix["strike_rate"].isna().all()


def test_unknown_player_or_pairing_returns_no_data() -> None:
    assert preview.player_role("Nobody") == "unknown"
    assert preview.player_vs_team("Nobody", SRH)["message"] == preview.NO_DATA

    card = preview.player_card("Nobody", RCB, SRH, VENUE)
    assert card["message"] == preview.NO_DATA
    assert card["advantages"] == []
    assert card["disadvantages"] == []

    # An unknown pairing must not raise.
    matrix = preview.matchup_matrix(["V Kohli"], ["Nobody"])
    assert isinstance(matrix, pd.DataFrame)


def test_override_csv_is_used_when_present(tmp_path) -> None:
    auto = preview.likely_xi(RCB)
    squad = auto["pool"]["player"].head(12).tolist()

    override_path = tmp_path / "squad_override.csv"
    pd.DataFrame({"team": [RCB] * len(squad), "player": squad}).to_csv(
        override_path, index=False
    )

    result = preview.likely_xi(RCB, override_path=override_path)

    assert result["source"] == "override"
    assert result["message"] == "Squad override loaded from squad_override.csv"
    assert len(result["pool"]) == len(squad)
    assert set(result["xi"]["player"]) <= set(squad)

    # A team with no override rows still uses the automatic pool.
    fallback = preview.likely_xi(SRH, override_path=override_path)
    assert fallback["source"] == "auto"


def test_new_franchise_returns_a_message(tmp_path) -> None:
    result = preview.likely_xi("New Franchise 2027")

    assert result["xi"].empty
    assert "No match data" in result["message"]

    override_path = tmp_path / "squad_override.csv"
    pd.DataFrame(
        {
            "team": ["New Franchise 2027", "New Franchise 2027"],
            "player": ["Player One", "Player Two"],
        }
    ).to_csv(override_path, index=False)

    with_override = preview.likely_xi("New Franchise 2027", override_path=override_path)
    assert set(with_override["xi"]["player"]) == {"Player One", "Player Two"}
    assert "short of 11" in with_override["message"]


def test_player_card_advantages_are_reliable() -> None:
    card = preview.player_card("V Kohli", RCB, SRH, VENUE)

    assert card["message"] is None
    assert card["role"] == "batter"
    for item in card["advantages"] + card["disadvantages"]:
        assert item["reliability"] == preview.RELIABLE
        assert item["sample_size"] > 0
        assert item["reason"]
    assert card["neutral"]


def test_player_form_and_phase_profile() -> None:
    form = preview.player_form("V Kohli", last_n_matches=5)
    assert form["message"] is None
    assert len(form["matches"]) == 5
    assert int(form["matches"]["balls_faced"].sum()) == form["summary"]["batting"][
        "balls_faced"
    ]

    phases = preview.phase_profile("V Kohli")
    assert list(phases["phase"]) == ["powerplay", "middle", "death"]
    assert int(phases["batting_balls"].sum()) == 6_930


def test_team_preview_structure_and_speed() -> None:
    start = time.perf_counter()
    result = preview.team_preview(RCB, SRH, "Bengaluru")
    elapsed = time.perf_counter() - start

    assert result["message"] is None
    assert result["venue"] == VENUE
    assert result["head_to_head"]["summary"]["matches"] == 27
    assert result["venue_stats"]["avg_first_innings"] > 0
    assert not result["toss_trend"].empty
    assert set(result["recent_form"]) == {RCB, SRH}
    assert not result["key_matchups"].empty
    assert elapsed < 2.0


def test_team_preview_unknown_venue_and_team() -> None:
    unknown_venue = preview.team_preview(RCB, SRH, "Nowhere Ground")
    assert "Unknown venue" in unknown_venue["message"]

    unknown_team = preview.team_preview("New Franchise 2027", SRH, VENUE)
    assert "No history" in unknown_team["message"]


def test_team_venue_breakdown_rcb_vs_srh() -> None:
    breakdown = preview.team_venue_breakdown(RCB, SRH)

    assert not breakdown.empty
    assert set(breakdown["team"]) == {RCB, SRH}
    assert breakdown["venue"].nunique() >= 10
    assert breakdown["win_pct"].between(0, 100).all()
    assert breakdown["reliability"].isin(
        {preview.RELIABLE, preview.LIMITED, preview.NO_DATA}
    ).all()
    # A row must never claim more wins than decided matches.
    assert (breakdown["wins"] <= breakdown["decided_matches"]).all()


def test_team_preview_all_stadiums_uses_breakdown_and_skips_venue_stats() -> None:
    result = preview.team_preview(RCB, SRH, preview.ALL_STADIUMS_LABEL)

    assert result["message"] is None
    assert result["all_stadiums"] is True
    assert result["venue"] == preview.ALL_STADIUMS_LABEL
    assert result["venue_stats"] == {}
    assert result["head_to_head"]["summary"]["matches"] == 27
    assert not result["venue_breakdown"].empty
    assert not result["key_matchups"].empty


def test_player_card_all_stadiums_skips_venue_rules() -> None:
    card = preview.player_card("V Kohli", RCB, SRH, preview.ALL_STADIUMS_LABEL)

    assert card["message"] is None
    assert card["venue_stats"]["message"] == "Venue not selected"
    rules = [item["rule"] for item in card["neutral"]]
    assert any("venue" in rule for rule in rules)
    named_rules = [
        item["rule"]
        for item in card["advantages"] + card["disadvantages"]
    ]
    assert not any("at_venue" in rule for rule in named_rules)
