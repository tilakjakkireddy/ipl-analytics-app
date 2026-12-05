"""Profile the raw Cricsheet data and write docs/data_exploration.md.

Run this before cleaning:
    python -m src.explore_data
"""

from __future__ import annotations

from datetime import datetime

import pandas as pd

from src.cleaning_rules import CANONICAL_TEAMS, CANONICAL_VENUES
from src.config import EXPLORATION_DOC, MATCHES_DIR, PROJECT_ROOT, ensure_directories
from src.data_loader import load_raw_matches
from src.reporting import markdown_table


def null_profile(df: pd.DataFrame) -> pd.DataFrame:
    """Return column, dtype, null count, and null percentage."""
    nulls = df.isna().sum()
    profile = pd.DataFrame(
        {
            "column": df.columns,
            "dtype": [str(dtype) for dtype in df.dtypes],
            "null_count": nulls.values,
            "null_pct": (nulls.values / len(df) * 100).round(2),
        }
    )
    return profile.sort_values("null_count", ascending=False, ignore_index=True)


def season_profile(df: pd.DataFrame) -> pd.DataFrame:
    """Summarise matches and deliveries per season label."""
    seasons = (
        df.groupby("season", as_index=False)
        .agg(
            matches=("match_id", "nunique"),
            deliveries=("match_id", "size"),
            first_date=("start_date", "min"),
            last_date=("start_date", "max"),
        )
        .sort_values("first_date", ignore_index=True)
    )
    return seasons


def count_values(values: pd.Series, index_name: str) -> pd.DataFrame:
    """Count values, including missing ones, as a two-column table."""
    counts = values.value_counts(dropna=False).rename_axis(index_name)
    return counts.reset_index(name="deliveries")


def quality_checks(df: pd.DataFrame) -> pd.DataFrame:
    """Run simple integrity checks and return a check/result table."""
    parsed_dates = pd.to_datetime(df["start_date"], errors="coerce")
    extra_columns = ["wides", "noballs", "byes", "legbyes", "penalty"]
    extras_match = (
        df[extra_columns].fillna(0).sum(axis=1) == df["extras"].fillna(0)
    ).mean()
    delivery_numbers = df["ball"].str.split(".").str[1].astype(int)
    actual_delivery_numbers = df["actual_delivery"].str.split(".").str[1].astype(int)

    checks = [
        ("Rows with unparseable start_date", int(parsed_dates.isna().sum())),
        ("Rows where ball is not over.delivery", int((~df["ball"].str.match(r"^\d+\.\d+$")).sum())),
        ("Rows where actual_delivery is not over.delivery", int((~df["actual_delivery"].str.match(r"^\d+\.\d+$")).sum())),
        ("Rows with delivery number above 6 (extras extend the over)", int((delivery_numbers > 6).sum())),
        ("Rows with actual_delivery number above 6 (rare source quirk)", int((actual_delivery_numbers > 6).sum())),
        ("Rows where extras equals the sum of extras columns", f"{extras_match:.2%}"),
        ("Exact duplicate rows", int(df.duplicated().sum())),
        ("Duplicate (match_id, innings, ball) keys", int(df.duplicated(["match_id", "innings", "ball"]).sum())),
        ("Super-over deliveries (innings > 2)", int((df["innings"] > 2).sum())),
        ("Matches with a super over", int(df.loc[df["innings"] > 2, "match_id"].nunique())),
        ("Wides", int((df["wides"].fillna(0) > 0).sum())),
        ("No-balls", int((df["noballs"].fillna(0) > 0).sum())),
        ("Retired hurt entries", int((df["wicket_type"] == "retired hurt").sum())),
        ("Rows with runs_off_bat outside 0-6", int((~df["runs_off_bat"].between(0, 6)).sum())),
    ]
    return pd.DataFrame(checks, columns=["check", "result"])


def build_report(df: pd.DataFrame) -> str:
    """Build the full Markdown exploration report."""
    parsed_dates = pd.to_datetime(df["start_date"], errors="coerce")
    teams = count_values(
        pd.concat([df["batting_team"], df["bowling_team"]], ignore_index=True),
        "team",
    )
    venues = count_values(df["venue"], "venue")
    seasons = season_profile(df)

    try:
        matches_display = MATCHES_DIR.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        matches_display = MATCHES_DIR.as_posix()

    overview = pd.DataFrame(
        [
            ("Deliveries (rows)", f"{len(df):,}"),
            ("Matches", f"{df['match_id'].nunique():,}"),
            ("Seasons", f"{df['season'].nunique()} ({df['season'].min()} to {df['season'].max()})"),
            ("Date range", f"{parsed_dates.min():%Y-%m-%d} to {parsed_dates.max():%Y-%m-%d}"),
            ("Raw team labels", df["batting_team"].nunique()),
            ("Raw venue labels", df["venue"].nunique()),
            ("Columns", df.shape[1]),
        ],
        columns=["metric", "value"],
    )

    sample_columns = [
        "match_id",
        "season",
        "start_date",
        "venue",
        "innings",
        "ball",
        "batting_team",
        "bowling_team",
        "runs_off_bat",
        "extras",
        "wicket_type",
    ]

    # Demonstrates why ball must be text: 0.10 would become 0.1 as a float.
    float_ball_duplicates = (
        df.assign(_ball_float=df["ball"].astype(float))
        .duplicated(["match_id", "innings", "_ball_float"])
        .sum()
    )

    findings = [
        f"The raw dataset has **{len(df):,} deliveries** across **{df['match_id'].nunique():,} matches** and **{df['season'].nunique()} seasons** ({df['season'].min()}-{df['season'].max()}).",
        f"Team names are mostly clean, but **{df['batting_team'].nunique()} raw labels collapse to {len(CANONICAL_TEAMS)} franchises** after applying renames such as Delhi Daredevils -> Delhi Capitals, Kings XI Punjab -> Punjab Kings, and Royal Challengers Bangalore -> Royal Challengers Bengaluru.",
        f"Venue names are messier: **{df['venue'].nunique()} raw labels collapse to {len(CANONICAL_VENUES)} venues** after removing city suffixes and merging renamed grounds. For example, 'Feroz Shah Kotla' and 'Arun Jaitley Stadium, Delhi' are the same ground.",
        "Missing values are **structural**, not random: extras columns are blank when the value is zero, and wicket/fielder columns are blank when no wicket or fielder is involved. Key identifiers and dates have no nulls.",
        "`ball` is an `over.delivery` string, not a normal decimal. Values such as `0.10` and `0.11` occur when extras extend an over, so the column is read as text and split into over and delivery numbers during cleaning.",
        "`actual_delivery` tracks the scorecard ball number and can differ from `ball` after wides/no-balls. Both are preserved; `over_number` is derived from `ball`, and `actual_delivery_in_over` from `actual_delivery`.",
        f"There are **no exact duplicate rows**, and **no duplicate (match_id, innings, ball) keys** once `ball` is read as text. Parsing `ball` as a float would create **{float_ball_duplicates} false duplicate keys** because `0.10` becomes `0.1`.",
        f"Super overs appear as innings 3-6: **{(df['innings'] > 2).sum()} deliveries in {df.loc[df['innings'] > 2, 'match_id'].nunique()} matches**.",
        "`extras` is the total of wides, no-balls, byes, leg-byes, and penalty runs, so total runs per delivery can be calculated as `runs_off_bat + extras`.",
    ]

    lines = [
        "# IPL Ball-by-Ball Data Exploration",
        "",
        f"> Generated on {datetime.now():%Y-%m-%d %H:%M} from the raw Cricsheet IPL archive.",
        "",
        "**Source:** https://cricsheet.org/downloads/ (Men's IPL, CSV2 format)  ",
        f"**Raw files:** `{matches_display}`  ",
        "**Combined file used:** `all_matches.csv`",
        "",
        "## 1. Dataset overview",
        "",
        markdown_table(overview),
        "",
        "## 2. Columns, data types, and missing values",
        "",
        f"The raw table has **{df.shape[0]:,} rows and {df.shape[1]} columns**.",
        "",
        markdown_table(null_profile(df)),
        "",
        "## 3. Duplicates",
        "",
        markdown_table(
            pd.DataFrame(
                [
                    ("Exact duplicate rows", int(df.duplicated().sum())),
                    ("Duplicate (match_id, innings, ball)", int(df.duplicated(["match_id", "innings", "ball"]).sum())),
                ],
                columns=["check", "count"],
            )
        ),
        "",
        "## 4. Raw team names",
        "",
        f"**{df['batting_team'].nunique()} distinct labels** appear across the batting and bowling columns.",
        "",
        markdown_table(teams),
        "",
        "## 5. Raw venue names",
        "",
        f"**{df['venue'].nunique()} distinct labels** appear in the raw data.",
        "",
        markdown_table(venues),
        "",
        "## 6. Seasons",
        "",
        markdown_table(seasons),
        "",
        "## 7. Sample rows",
        "",
        markdown_table(df[sample_columns].head(5)),
        "",
        "## 8. Data quality checks",
        "",
        markdown_table(quality_checks(df)),
        "",
        "## 9. Key findings",
        "",
    ]
    lines.extend(f"- {finding}" for finding in findings)
    lines.append("")

    return "\n".join(lines)


def main() -> None:
    ensure_directories()
    df = load_raw_matches()
    report = build_report(df)
    EXPLORATION_DOC.write_text(report, encoding="utf-8")
    print(f"Wrote exploration report to {EXPLORATION_DOC}")


if __name__ == "__main__":
    main()
