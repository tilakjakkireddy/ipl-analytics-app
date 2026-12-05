"""Small helpers for building Markdown reports without extra packages."""

from __future__ import annotations

import pandas as pd


def _format_cell(value: object) -> str:
    """Turn a value into a safe Markdown table cell."""
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).replace("|", "\\|").replace("\n", " ")


def markdown_table(frame: pd.DataFrame, index: bool = False) -> str:
    """Render a DataFrame as a GitHub-flavoured Markdown table."""
    if index:
        frame = frame.reset_index()

    headers = [_format_cell(column) for column in frame.columns]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]

    for row in frame.itertuples(index=False, name=None):
        cells = [_format_cell(value) for value in row]
        lines.append("| " + " | ".join(cells) + " |")

    return "\n".join(lines)
