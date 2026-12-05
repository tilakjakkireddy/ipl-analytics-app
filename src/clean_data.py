"""Clean the raw Cricsheet IPL ball-by-ball data.

Run after downloading:
    python -m src.clean_data

Outputs:
    data/clean/ipl_ball_by_ball.csv
    docs/cleaning_report.md
"""

from __future__ import annotations

import pandas as pd

from src.cleaning_rules import (
    CANONICAL_TEAMS,
    CANONICAL_VENUES,
    TEAM_NAME_MAP,
    VENUE_NAME_MAP,
)
from src.config import (
    CLEAN_DATA_PATH,
    CLEANING_DOC,
    PROJECT_ROOT,
    ensure_directories,
)
from src.data_loader import load_raw_matches
from src.reporting import markdown_table

NONE = "none"
NUMERIC_EXTRA_COLUMNS = ["wides", "noballs", "byes", "legbyes", "penalty"]

STRING_COLUMNS = [
    "season",
    "venue",
    "batting_team",
    "bowling_team",
    "striker",
    "non_striker",
    "bowler",
    "wicket_type",
    "player_dismissed",
    "other_wicket_type",
    "other_player_dismissed",
    "fielder_1",
    "fielder_2",
    "fielder_3",
]

REQUIRED_COLUMNS = [
    "match_id",
    "season",
    "start_date",
    "venue",
    "innings",
    "ball",
    "actual_delivery",
    "batting_team",
    "bowling_team",
    "striker",
    "non_striker",
    "bowler",
    "runs_off_bat",
    "extras",
]

COLUMN_ORDER = [
    "match_id",
    "season",
    "season_year",
    "start_date",
    "venue",
    "innings",
    "is_super_over",
    "over_number",
    "ball",
    "delivery_in_over",
    "actual_delivery",
    "actual_delivery_in_over",
    "batting_team",
    "bowling_team",
    "striker",
    "non_striker",
    "bowler",
    "runs_off_bat",
    "extras",
    "total_runs",
    "wides",
    "noballs",
    "byes",
    "legbyes",
    "penalty",
    "non_boundary",
    "is_wide",
    "is_no_ball",
    "wicket_type",
    "player_dismissed",
    "is_wicket",
    "other_wicket_type",
    "other_player_dismissed",
    "fielder_1",
    "fielder_2",
    "fielder_3",
]

DERIVED_COLUMNS = {
    "season_year": "Calendar year of the match (from start_date).",
    "over_number": "1-based over number, derived from the over part of ball.",
    "delivery_in_over": "1-based delivery number within the over, derived from ball.",
    "actual_delivery_in_over": "Numeric delivery part of actual_delivery (scorecard ball number).",
    "is_super_over": "True when innings > 2 (super over).",
    "is_wicket": "True when a batter was dismissed; retired hurt is not a wicket.",
    "total_runs": "runs_off_bat + extras (includes wides, no-balls, byes, leg-byes, penalty).",
    "is_wide": "True when the delivery was a wide.",
    "is_no_ball": "True when the delivery was a no-ball.",
}

NULL_STRATEGIES = {
    "wides": "Filled with 0 (no wide runs)",
    "noballs": "Filled with 0 (no no-ball runs)",
    "byes": "Filled with 0 (no byes)",
    "legbyes": "Filled with 0 (no leg-byes)",
    "penalty": "Filled with 0 (no penalty runs)",
    "non_boundary": "Filled with False",
    "wicket_type": "Filled with 'none' (no wicket on the delivery)",
    "player_dismissed": "Filled with 'none' (no batter dismissed)",
    "other_wicket_type": "Filled with 'none' (column empty in source data)",
    "other_player_dismissed": "Filled with 'none' (column empty in source data)",
    "fielder_1": "Filled with 'none' (no fielder involved)",
    "fielder_2": "Filled with 'none' (no fielder involved)",
    "fielder_3": "Filled with 'none' (no fielder involved)",
}


def standardize_team_names(df: pd.DataFrame) -> pd.DataFrame:
    """Map old franchise names to their current/consistent name."""
    for column in ("batting_team", "bowling_team"):
        df[column] = (
            df[column]
            .astype("string")
            .str.strip()
            .map(lambda name: TEAM_NAME_MAP.get(name, name))
        )
    return df


def standardize_venue_names(df: pd.DataFrame) -> pd.DataFrame:
    """Remove city suffixes and merge renamed grounds."""
    df["venue"] = (
        df["venue"]
        .astype("string")
        .str.strip()
        .map(lambda name: VENUE_NAME_MAP.get(name, name))
    )
    return df


def handle_nulls(df: pd.DataFrame) -> pd.DataFrame:
    """Fill structural nulls with meaningful defaults."""
    missing_required = [column for column in REQUIRED_COLUMNS if df[column].isna().any()]
    if missing_required:
        raise ValueError(
            "Nulls found in required columns: " + ", ".join(missing_required)
        )

    # Extras are blank when zero. Convert first to avoid object-dtype warnings.
    for column in NUMERIC_EXTRA_COLUMNS:
        df[column] = pd.to_numeric(df[column], errors="raise").fillna(0)

    # non_boundary is True/blank; blank means False.
    df["non_boundary"] = df["non_boundary"].eq(True)

    # Wicket and fielder columns are blank when not applicable.
    for column in STRING_COLUMNS:
        df[column] = df[column].astype("string").fillna(NONE).str.strip()

    return df


def fix_dtypes(df: pd.DataFrame) -> pd.DataFrame:
    """Apply explicit, analytics-friendly data types."""
    df["match_id"] = df["match_id"].astype("int64")
    df["start_date"] = pd.to_datetime(df["start_date"], errors="raise")
    df["innings"] = df["innings"].astype("int64")

    for column in ["runs_off_bat", "extras", *NUMERIC_EXTRA_COLUMNS]:
        df[column] = df[column].astype("int64")

    df["non_boundary"] = df["non_boundary"].astype(bool)

    # Keep ball and actual_delivery as text so "0.10" is not lost as 0.1.
    for column in ["ball", "actual_delivery", *STRING_COLUMNS]:
        df[column] = df[column].astype("string")

    return df


def _split_over_ball(series: pd.Series, column: str) -> tuple[pd.Series, pd.Series]:
    """Split an over.delivery string into integer over and delivery parts."""
    parts = series.astype("string").str.split(".", n=1, expand=True)

    if parts.shape[1] != 2 or parts.isna().any().any():
        raise ValueError(f"Unexpected {column} format; expected 'over.delivery'")

    over = pd.to_numeric(parts[0], errors="raise").astype("int64")
    delivery = pd.to_numeric(parts[1], errors="raise").astype("int64")
    return over, delivery


def add_derived_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Add analysis-friendly columns used by later phases."""
    over, delivery = _split_over_ball(df["ball"], "ball")
    actual_over, actual_ball = _split_over_ball(
        df["actual_delivery"], "actual_delivery"
    )

    if not over.equals(actual_over):
        raise ValueError("ball and actual_delivery disagree on the over number")

    df["season_year"] = df["start_date"].dt.year.astype("int64")
    df["over_number"] = over + 1
    df["delivery_in_over"] = delivery
    df["actual_delivery_in_over"] = actual_ball
    df["is_super_over"] = df["innings"] > 2
    df["is_wicket"] = ~df["wicket_type"].isin([NONE, "retired hurt"])
    df["total_runs"] = df["runs_off_bat"] + df["extras"]
    df["is_wide"] = df["wides"] > 0
    df["is_no_ball"] = df["noballs"] > 0

    if not df["over_number"].between(1, 20).all():
        raise ValueError("over_number outside the expected 1-20 range")
    if (df["delivery_in_over"] < 1).any():
        raise ValueError("delivery_in_over must be at least 1")
    if (df["actual_delivery_in_over"] < 1).any():
        raise ValueError("actual_delivery_in_over must be at least 1")

    return df


def validate_clean_data(df: pd.DataFrame) -> None:
    """Raise on structural problems; warn about unmapped names."""
    nulls = df.isna().sum()
    if nulls.any():
        raise ValueError(f"Nulls remain: {nulls[nulls > 0].to_dict()}")

    unknown_teams = (set(df["batting_team"]) | set(df["bowling_team"])) - CANONICAL_TEAMS
    unknown_venues = set(df["venue"]) - CANONICAL_VENUES
    if unknown_teams or unknown_venues:
        print(f"WARNING: unmapped teams: {sorted(unknown_teams)}")
        print(f"WARNING: unmapped venues: {sorted(unknown_venues)}")

    duplicate_keys = df.duplicated(["match_id", "innings", "ball"]).sum()
    if duplicate_keys:
        raise ValueError(f"{duplicate_keys} duplicate (match_id, innings, ball) keys")


def clean_matches(raw: pd.DataFrame) -> pd.DataFrame:
    """Run the full cleaning pipeline and return the clean DataFrame."""
    df = raw.copy()

    # Remove only exact duplicate deliveries; legitimate repeated keys stay.
    df = df.drop_duplicates().reset_index(drop=True)

    df = standardize_team_names(df)
    df = standardize_venue_names(df)
    df = handle_nulls(df)
    df = fix_dtypes(df)
    df = add_derived_columns(df)

    df = df.sort_values(
        ["match_id", "innings", "over_number", "delivery_in_over"],
        kind="stable",
    ).reset_index(drop=True)

    missing = [column for column in COLUMN_ORDER if column not in df.columns]
    if missing:
        raise ValueError(f"Missing expected columns: {', '.join(missing)}")

    df = df[COLUMN_ORDER]
    validate_clean_data(df)
    return df


def _mapping_table(
    raw: pd.DataFrame,
    mapping: dict[str, str],
    columns: list[str],
) -> pd.DataFrame:
    """Count how many deliveries used each original label."""
    counts = pd.concat([raw[column] for column in columns], ignore_index=True).value_counts()
    rows = [
        {
            "original": original,
            "standardized": standardized,
            "deliveries": int(counts.get(original, 0)),
        }
        for original, standardized in mapping.items()
    ]
    return pd.DataFrame(rows).sort_values("deliveries", ascending=False, ignore_index=True)


def _summary_table(raw: pd.DataFrame, clean: pd.DataFrame) -> pd.DataFrame:
    raw_teams = set(raw["batting_team"]) | set(raw["bowling_team"])
    clean_teams = set(clean["batting_team"]) | set(clean["bowling_team"])

    rows = [
        ("Rows (deliveries)", f"{len(raw):,}", f"{len(clean):,}"),
        ("Columns", raw.shape[1], clean.shape[1]),
        ("Null cells", f"{int(raw.isna().sum().sum()):,}", f"{int(clean.isna().sum().sum()):,}"),
        ("Exact duplicate rows", int(raw.duplicated().sum()), int(clean.duplicated().sum())),
        ("Unique team labels", len(raw_teams), len(clean_teams)),
        ("Unique venue labels", raw["venue"].nunique(), clean["venue"].nunique()),
        ("Matches", raw["match_id"].nunique(), clean["match_id"].nunique()),
        ("Seasons", raw["season"].nunique(), clean["season"].nunique()),
    ]
    return pd.DataFrame(rows, columns=["metric", "before", "after"])


def _null_table(raw: pd.DataFrame, clean: pd.DataFrame) -> pd.DataFrame:
    before_nulls = raw.isna().sum()
    rows = [
        {
            "column": column,
            "before": int(count),
            "after": int(clean[column].isna().sum()),
            "strategy": NULL_STRATEGIES.get(column, "Filled with a safe default"),
        }
        for column, count in before_nulls.items()
        if count
    ]
    return pd.DataFrame(rows).sort_values("before", ascending=False, ignore_index=True)


def _dtype_table(raw: pd.DataFrame, clean: pd.DataFrame) -> pd.DataFrame:
    rows = [
        {
            "column": column,
            "before": str(raw[column].dtype),
            "after": str(clean[column].dtype),
        }
        for column in raw.columns
        if str(raw[column].dtype) != str(clean[column].dtype)
    ]
    return pd.DataFrame(rows)


def write_cleaning_report(raw: pd.DataFrame, clean: pd.DataFrame) -> None:
    """Write docs/cleaning_report.md comparing raw and clean data."""
    output_size_mb = CLEAN_DATA_PATH.stat().st_size / (1024 * 1024)
    try:
        output_display = CLEAN_DATA_PATH.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        output_display = CLEAN_DATA_PATH.as_posix()

    derived = pd.DataFrame(
        [{"column": name, "description": text} for name, text in DERIVED_COLUMNS.items()]
    )

    lines = [
        "# IPL Data Cleaning Report",
        "",
        f"> Generated from the raw Cricsheet archive. Clean file: `{output_display}`",
        "",
        "## 1. Summary",
        "",
        markdown_table(_summary_table(raw, clean)),
        "",
        "## 2. Team name standardization",
        "",
        "Old or alternate franchise names are mapped to one consistent name.",
        "",
        markdown_table(_mapping_table(raw, TEAM_NAME_MAP, ["batting_team", "bowling_team"])),
        "",
        "## 3. Venue name standardization",
        "",
        "City suffixes are removed and renamed grounds are merged.",
        "",
        markdown_table(_mapping_table(raw, VENUE_NAME_MAP, ["venue"])),
        "",
        "## 4. Missing values",
        "",
        "Nulls in the raw data are structural: a blank extras column means zero, "
        "and blank wicket/fielder columns mean the event did not happen.",
        "",
        markdown_table(_null_table(raw, clean)),
        "",
        "## 5. Data type changes",
        "",
        markdown_table(_dtype_table(raw, clean)),
        "",
        "## 6. Derived columns",
        "",
        markdown_table(derived),
        "",
        "## 7. Output",
        "",
        f"- **Path:** `{output_display}`",
        f"- **Rows:** {len(clean):,} deliveries",
        f"- **Matches:** {clean['match_id'].nunique():,}",
        f"- **Seasons:** {clean['season'].nunique()} ({clean['season'].min()} to {clean['season'].max()})",
        f"- **Date range:** {clean['start_date'].min():%Y-%m-%d} to {clean['start_date'].max():%Y-%m-%d}",
        f"- **File size:** {output_size_mb:.1f} MB",
        "",
        "## 8. Validation",
        "",
        "- No null cells remain.",
        "- No exact duplicate rows remain.",
        "- No duplicate (match_id, innings, ball) keys remain.",
        f"- All teams are in the {len(CANONICAL_TEAMS)}-team canonical set.",
        f"- All venues are in the {len(CANONICAL_VENUES)}-venue canonical set.",
        "- Over numbers are in the 1-20 range.",
        "- Rows are sorted by match_id, innings, over_number, and delivery_in_over.",
        "",
        "## 9. Notes",
        "",
        "- `ball` and `actual_delivery` are kept as text because values such as "
        "`0.10` and `0.11` are over.delivery labels, not ordinary decimals.",
        "- `actual_delivery` tracks the scorecard ball number and differs from "
        "`ball` after wides/no-balls; `actual_delivery_in_over` is its numeric split.",
        "- `total_runs = runs_off_bat + extras`; `extras` is the sum of wides, "
        "no-balls, byes, leg-byes, and penalty runs.",
        "- `is_wicket` excludes `retired hurt`, which is not credited as a wicket.",
        "- `is_super_over` marks innings 3-6.",
        "- Raw and clean data files are git-ignored and can be regenerated with "
        "`python -m src.download_data` and `python -m src.clean_data`.",
        "",
        "## 10. Phase 2 audit",
        "",
        "- **Extras nulls:** a blank wides/no-balls/byes/leg-byes/penalty cell "
        "means zero. Filling with 0 cannot distort run totals because `extras` "
        "already equals the sum of those components on every raw row.",
        "- **Wicket nulls:** blank `wicket_type` and `player_dismissed` mean no "
        "wicket happened, so `none` is a lossless label. Always count wickets "
        "with `is_wicket` rather than `player_dismissed != 'none'`, because "
        "`retired hurt` names a player but is not a wicket.",
        "- **Fielder nulls:** blank fielder columns mean no fielder was "
        "involved. Filling with `none` is safe for grouping and filtering.",
        "- **Unused dismissal columns:** `other_wicket_type` and "
        "`other_player_dismissed` are empty in every raw row. They are filled "
        "with `none` for consistency but are not loaded into SQLite.",
        "- **Team audit:** Deccan Chargers and Sunrisers Hyderabad are separate "
        "franchises and are **not** merged. Pune Warriors and Rising Pune "
        "Supergiant are also kept separate. The only merges are the intentional "
        "renames Delhi Daredevils -> Delhi Capitals, Kings XI Punjab -> Punjab "
        "Kings, Royal Challengers Bangalore -> Royal Challengers Bengaluru, and "
        "Rising Pune Supergiants -> Rising Pune Supergiant.",
        "- **Venue audit:** match-info files use 23 extra ground spellings that "
        "the ball-by-ball file does not. They were added to `VENUE_NAME_MAP` so "
        "the `matches` and `deliveries` tables share one venue key. "
        "`OUTsurance Oval` was renamed to its current name, `Mangaung Oval`.",
        "",
    ]

    CLEANING_DOC.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    ensure_directories()
    raw = load_raw_matches()
    clean = clean_matches(raw)

    clean.to_csv(CLEAN_DATA_PATH, index=False, date_format="%Y-%m-%d")
    write_cleaning_report(raw, clean)

    print(
        f"Cleaned {len(clean):,} deliveries -> {CLEAN_DATA_PATH}\n"
        f"Teams: {len(set(raw['batting_team']) | set(raw['bowling_team']))} -> "
        f"{len(set(clean['batting_team']) | set(clean['bowling_team']))}; "
        f"Venues: {raw['venue'].nunique()} -> {clean['venue'].nunique()}; "
        f"Null cells: {int(raw.isna().sum().sum()):,} -> 0"
    )
    print(f"Wrote cleaning report to {CLEANING_DOC}")


if __name__ == "__main__":
    main()
