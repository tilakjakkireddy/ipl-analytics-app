"""Load raw Cricsheet ball-by-ball CSV data."""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from src.config import MATCHES_DIR

# Cricsheet names per-match files with the numeric match id, e.g. 1082591.csv.
# The archive also contains 1082591_info.csv, all_matches.csv, and README.txt.
MATCH_FILE_RE = re.compile(r"^\d+\.csv$")

# Read these as text: values such as "0.10" must not become the float 0.1.
BALL_DTYPES = {"ball": "string", "actual_delivery": "string"}


def find_match_files(matches_dir: Path = MATCHES_DIR) -> list[Path]:
    """Return the per-match ball-by-ball CSV files in a directory."""
    if not matches_dir.exists():
        return []
    return sorted(
        path
        for path in matches_dir.iterdir()
        if path.is_file() and MATCH_FILE_RE.match(path.name)
    )


def load_raw_matches(matches_dir: Path = MATCHES_DIR) -> pd.DataFrame:
    """Load all raw deliveries into one DataFrame.

    Cricsheet ships ``all_matches.csv``, a single concatenated file. It is
    faster to read than 1,200+ individual CSVs, so prefer it when present.
    """
    combined_file = matches_dir / "all_matches.csv"

    if combined_file.exists():
        df = pd.read_csv(combined_file, dtype=BALL_DTYPES, low_memory=False)
        print(f"Loaded {len(df):,} deliveries from {combined_file.name}")
        return df

    match_files = find_match_files(matches_dir)
    if not match_files:
        raise FileNotFoundError(
            f"No Cricsheet CSV files found in {matches_dir}. "
            "Run: python -m src.download_data"
        )

    frames = [
        pd.read_csv(path, dtype=BALL_DTYPES, low_memory=False)
        for path in match_files
    ]
    df = pd.concat(frames, ignore_index=True)
    print(f"Loaded {len(df):,} deliveries from {len(match_files):,} match files")
    return df
