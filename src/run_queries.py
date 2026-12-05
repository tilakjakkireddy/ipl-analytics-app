"""Run every SQL analysis file against the IPL SQLite database.

Run after building the database:
    python -m src.run_queries

Outputs:
    docs/sql_results.md
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from src.config import DB_PATH, SQL_DIR, SQL_RESULTS_DOC
from src.reporting import markdown_table

# Facts from Phase 1 that the database must reproduce.
EXPECTED_MATCHES = 1_243
EXPECTED_DELIVERIES = 295_732
EXPECTED_NO_RESULTS = 9
EXPECTED_TIE_SO = 16
MAX_PREVIEW_ROWS = 10

QUERY_MARKER = re.compile(r"^--\s*@query\s+(\S+)")


@dataclass
class SqlQuery:
    """One named SQL query parsed from a .sql file."""

    name: str
    source_file: str
    title: str = ""
    question: str = ""
    sql_lines: list[str] = field(default_factory=list)

    @property
    def sql(self) -> str:
        return "\n".join(self.sql_lines).strip()


def parse_sql_file(path: Path) -> list[SqlQuery]:
    """Split a .sql file into queries using the `-- @query` markers."""
    queries: list[SqlQuery] = []
    current: SqlQuery | None = None

    for line in path.read_text(encoding="utf-8").splitlines():
        marker = QUERY_MARKER.match(line)
        if marker:
            if current is not None:
                queries.append(current)
            current = SqlQuery(name=marker.group(1), source_file=path.name)
            continue
        if current is None:
            continue
        if line.startswith("-- @title"):
            current.title = line.split("-- @title", maxsplit=1)[1].strip()
        elif line.startswith("-- @question"):
            current.question = line.split("-- @question", maxsplit=1)[1].strip()
        else:
            current.sql_lines.append(line)

    if current is not None:
        queries.append(current)
    return queries


def load_queries(sql_dir: Path = SQL_DIR) -> list[SqlQuery]:
    """Parse every .sql file in filename order."""
    files = sorted(sql_dir.glob("*.sql"))
    if not files:
        raise FileNotFoundError(f"No .sql files found in {sql_dir}")

    queries: list[SqlQuery] = []
    for path in files:
        queries.extend(parse_sql_file(path))
    return queries


def run_queries(connection: sqlite3.Connection, queries: list[SqlQuery]) -> dict[str, pd.DataFrame]:
    """Execute every query and return the results keyed by query name."""
    results: dict[str, pd.DataFrame] = {}
    for query in queries:
        if not query.sql:
            raise ValueError(f"{query.name}: query body is empty")
        results[query.name] = pd.read_sql_query(query.sql, connection)
    return results


def sanity_checks(
    connection: sqlite3.Connection, results: dict[str, pd.DataFrame]
) -> list[dict[str, object]]:
    """Compare query output with known IPL facts."""
    matches_count = connection.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
    deliveries_count = connection.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0]
    no_results = connection.execute(
        "SELECT COUNT(*) FROM matches WHERE result_type = 'no_result'"
    ).fetchone()[0]
    tie_so = connection.execute(
        "SELECT COUNT(*) FROM matches WHERE result_type = 'tie_so'"
    ).fetchone()[0]
    tie_so_without_winner = connection.execute(
        "SELECT COUNT(*) FROM matches WHERE result_type = 'tie_so' AND winner = 'none'"
    ).fetchone()[0]
    invalid_result_types = connection.execute(
        """
        SELECT COUNT(*) FROM matches
        WHERE result_type NOT IN ('normal', 'tie_so', 'no_result')
        """
    ).fetchone()[0]

    checks: list[dict[str, object]] = []

    def add(check: str, expected: object, actual: object) -> None:
        checks.append(
            {
                "check": check,
                "expected": expected,
                "actual": actual,
                "status": "PASS" if actual == expected else "FAIL",
            }
        )

    add("Queries executed", len(load_queries()), len(results))
    add("Matches table rows", EXPECTED_MATCHES, matches_count)
    add("Deliveries table rows", EXPECTED_DELIVERIES, deliveries_count)
    add("No-result matches", EXPECTED_NO_RESULTS, no_results)
    add("Super-over matches", EXPECTED_TIE_SO, tie_so)
    add("Super-over matches with a winner", 0, tie_so_without_winner)
    add("Invalid result types", 0, invalid_result_types)

    season_matches = int(results["matches_per_season"]["matches"].sum())
    add("Season match counts sum to table total", matches_count, season_matches)

    decided_appearances = int(results["overall_team_win_pct"]["decided_matches"].sum())
    add(
        "Decided team appearances exclude no-results",
        2 * (EXPECTED_MATCHES - EXPECTED_NO_RESULTS),
        decided_appearances,
    )

    top_scorers = results["top_run_scorers"]
    kohli_rows = top_scorers[top_scorers["batter"].str.contains("Kohli", na=False)]
    add("Virat Kohli is a top-15 run scorer", True, not kohli_rows.empty)

    kohli_runs = int(kohli_rows["runs"].iloc[0]) if not kohli_rows.empty else 0
    add("Virat Kohli has at least 9,000 runs", True, kohli_runs >= 9_000)

    top_wickets = int(results["top_wicket_takers"]["wickets"].iloc[0])
    add("Top wicket taker has 150+ wickets", True, top_wickets >= 150)

    add(
        "Every query returned rows",
        True,
        all(not frame.empty for frame in results.values()),
    )
    return checks


def _preview(frame: pd.DataFrame) -> str:
    """Render the first rows of a result frame as a Markdown table."""
    preview = frame.head(MAX_PREVIEW_ROWS)
    note = (
        f"*Showing {len(preview)} of {len(frame):,} rows.*"
        if len(frame) > MAX_PREVIEW_ROWS
        else f"*{len(frame):,} rows.*"
    )
    return markdown_table(preview) + "\n\n" + note


def write_results_doc(
    queries: list[SqlQuery],
    results: dict[str, pd.DataFrame],
    checks: list[dict[str, object]],
) -> None:
    """Write docs/sql_results.md with checks and a preview of each query."""
    check_frame = pd.DataFrame(checks)
    passed = int((check_frame["status"] == "PASS").sum())
    failed = len(check_frame) - passed

    lines = [
        "# IPL SQL Analysis Results",
        "",
        f"> Generated by `python -m src.run_queries` from `{DB_PATH.name}`.",
        "",
        "## Sanity checks",
        "",
        markdown_table(check_frame),
        "",
        f"**{passed} passed, {failed} failed.**",
        "",
    ]

    if failed:
        lines += [
            "> [!WARNING]",
            "> Some sanity checks failed. Review the table above before using these results.",
            "",
        ]

    for number, query in enumerate(queries, start=1):
        frame = results[query.name]
        lines += [
            f"## {number}. {query.title or query.name}",
            "",
            f"`{query.source_file}` - query `{query.name}`",
            "",
            f"**Business question:** {query.question}",
            "",
            _preview(frame),
            "",
        ]

    SQL_RESULTS_DOC.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    if not DB_PATH.exists():
        raise FileNotFoundError(f"{DB_PATH} not found. Run python -m src.build_database first.")

    queries = load_queries()
    connection = sqlite3.connect(DB_PATH)
    try:
        results = run_queries(connection, queries)
        checks = sanity_checks(connection, results)
    finally:
        connection.close()

    write_results_doc(queries, results, checks)

    failed = [check for check in checks if check["status"] == "FAIL"]
    print(f"Ran {len(queries)} queries and wrote {SQL_RESULTS_DOC}")
    for check in checks:
        print(f"  [{check['status']}] {check['check']}: {check['actual']} (expected {check['expected']})")
    if failed:
        print(f"WARNING: {len(failed)} sanity check(s) failed")


if __name__ == "__main__":
    main()
