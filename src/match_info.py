"""Read Cricsheet `*_info.csv` files into a match-level table.

The ball-by-ball CSV has no toss, winner, result margin, or city columns, so
those match facts are read from the per-match info files instead.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pandas as pd

from src.cleaning_rules import TEAM_NAME_MAP, VENUE_NAME_MAP
from src.config import MATCHES_DIR

# Values used when a match has no winner or no city in the source file.
NONE = "none"


def _read_info_file(path: Path) -> dict[str, list[str]]:
    """Return every `info,<key>,<value>` row grouped by key."""
    values: dict[str, list[str]] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.reader(handle):
            if len(row) < 3 or row[0] != "info":
                continue
            values.setdefault(row[1], []).append(row[2])
    return values


def _first(values: dict[str, list[str]], key: str, default: str | None = None) -> str | None:
    """Return the first value for a key, or a default."""
    items = values.get(key)
    return items[0] if items else default


def _season_year(season: str) -> int:
    """Convert a Cricsheet season label such as `2007/08` to 2008."""
    if "/" not in season:
        return int(season)
    start, end = season.split("/", maxsplit=1)
    return int(start[:2] + end) if len(end) == 2 else int(end)


def _canonical_team(name: str | None) -> str:
    """Apply the same franchise renames used by the clean delivery data."""
    if not name:
        return NONE
    return TEAM_NAME_MAP.get(name, name)


def _canonical_venue(name: str | None) -> str:
    """Apply the shared venue aliases used by the clean delivery data."""
    if not name:
        return NONE
    return VENUE_NAME_MAP.get(name, name)


def _result_fields(values: dict[str, list[str]]) -> dict[str, object]:
    """Build the winner, result text, result type, and margin.

    Cricsheet leaves `winner` blank for tied matches and records the
    super-over winner in `eliminator`. No-result matches have neither field.
    """
    winner = _first(values, "winner")
    eliminator = _first(values, "eliminator")
    runs = _first(values, "winner_runs")
    wickets = _first(values, "winner_wickets")
    outcome = _first(values, "outcome")

    if eliminator:
        return {
            "winner": _canonical_team(eliminator),
            "result": "won in super over",
            "result_type": "tie_so",
            "result_margin": None,
            "margin_type": "super_over",
        }

    if winner:
        if runs:
            return {
                "winner": _canonical_team(winner),
                "result": f"won by {runs} runs",
                "result_type": "normal",
                "result_margin": int(runs),
                "margin_type": "runs",
            }
        if wickets:
            return {
                "winner": _canonical_team(winner),
                "result": f"won by {wickets} wickets",
                "result_type": "normal",
                "result_margin": int(wickets),
                "margin_type": "wickets",
            }
        return {
            "winner": _canonical_team(winner),
            "result": "won",
            "result_type": "normal",
            "result_margin": None,
            "margin_type": "none",
        }

    # A tie without an eliminator is still a super-over match, but the winner
    # is unknown. Every tied IPL match in the current archive has an eliminator.
    if outcome == "tie":
        return {
            "winner": NONE,
            "result": "tie (super-over winner not recorded)",
            "result_type": "tie_so",
            "result_margin": None,
            "margin_type": "super_over",
        }

    return {
        "winner": NONE,
        "result": outcome or "unknown",
        "result_type": "no_result",
        "result_margin": None,
        "margin_type": "none",
    }


def _match_row(path: Path) -> dict[str, object]:
    """Turn one info file into one matches-table row."""
    values = _read_info_file(path)
    teams = values.get("team", [])
    if len(teams) != 2:
        raise ValueError(f"{path.name}: expected 2 teams, found {teams}")

    season = _first(values, "season")
    date = _first(values, "date")
    if not season or not date:
        raise ValueError(f"{path.name}: missing season or date")

    row: dict[str, object] = {
        "match_id": int(_first(values, "match_id", path.stem.replace("_info", ""))),
        "season": season,
        "season_year": _season_year(season),
        "date": pd.Timestamp(date.replace("/", "-")),
        "venue": _canonical_venue(_first(values, "venue")),
        "city": _first(values, "city", NONE) or NONE,
        "team1": _canonical_team(teams[0]),
        "team2": _canonical_team(teams[1]),
        "toss_winner": _canonical_team(_first(values, "toss_winner")),
        "toss_decision": _first(values, "toss_decision", NONE) or NONE,
        "method": _first(values, "method", NONE) or NONE,
        "player_of_match": _first(values, "player_of_match", NONE) or NONE,
        "match_number": int(_first(values, "match_number")) if _first(values, "match_number") else None,
    }
    row.update(_result_fields(values))
    return row


def load_match_info(matches_dir: Path = MATCHES_DIR) -> pd.DataFrame:
    """Load every `*_info.csv` file into one validated match-level DataFrame."""
    files = sorted(matches_dir.glob("*_info.csv"))
    if not files:
        raise FileNotFoundError(
            f"No *_info.csv files found in {matches_dir}. Run src.download_data first."
        )

    matches = pd.DataFrame([_match_row(path) for path in files])
    matches = matches.sort_values("match_id").reset_index(drop=True)

    if matches["match_id"].duplicated().any():
        duplicates = matches.loc[matches["match_id"].duplicated(), "match_id"].tolist()
        raise ValueError(f"Duplicate match_id values: {duplicates[:10]}")
    if matches[["team1", "team2", "venue", "toss_winner"]].isna().any().any():
        raise ValueError("Null values found in required match columns")

    # Store booleans/integers as plain Python values so SQLite stays simple.
    matches["match_number"] = matches["match_number"].astype("Int64")
    return matches


if __name__ == "__main__":
    frame = load_match_info()
    print(f"Loaded {len(frame):,} matches from {MATCHES_DIR}")
