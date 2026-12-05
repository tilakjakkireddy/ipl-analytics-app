"""Download and extract Cricsheet IPL ball-by-ball data (CSV format).

Usage:
    python -m src.download_data
    python -m src.download_data --force   # re-download even if data exists
"""

from __future__ import annotations

import argparse
import csv
import os
import shutil
import sys
import zipfile
from pathlib import Path

import requests

from src.config import ARCHIVE_PATH, MATCHES_DIR, ensure_directories
from src.data_loader import find_match_files

DEFAULT_URL = "https://cricsheet.org/downloads/ipl_male_csv2.zip"
FALLBACK_URLS = ("https://cricsheet.org/downloads/ipl_csv2.zip",)

REQUIRED_COLUMNS = {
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
    "wicket_type",
}


def candidate_urls() -> list[str]:
    """Return the configured download URL followed by known fallbacks."""
    primary = os.getenv("CRICSHEET_IPL_URL", DEFAULT_URL)
    urls = [primary]
    urls.extend(url for url in FALLBACK_URLS if url not in urls)
    return urls


def download_file(url: str, destination: Path) -> None:
    """Stream a URL to disk, writing through a temporary .part file."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(destination.suffix + ".part")

    with requests.get(url, stream=True, timeout=60) as response:
        response.raise_for_status()
        with partial.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    handle.write(chunk)

    partial.replace(destination)


def extract_csv_members(archive: Path, output_dir: Path) -> int:
    """Extract every CSV member from the zip into a flat folder."""
    output_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(archive) as zip_file:
        members = [
            member
            for member in zip_file.infolist()
            if not member.is_dir() and member.filename.lower().endswith(".csv")
        ]
        if not members:
            raise ValueError(f"No CSV files found inside {archive.name}")

        for member in members:
            # Flatten the archive layout; Cricsheet CSV member names are unique.
            target = output_dir / Path(member.filename).name
            with zip_file.open(member) as source, target.open("wb") as destination:
                shutil.copyfileobj(source, destination)

    return len(members)


def validate_data(matches_dir: Path = MATCHES_DIR) -> int:
    """Check that extracted data exists and has the expected columns."""
    match_files = find_match_files(matches_dir)
    if not match_files:
        raise ValueError(f"No per-match CSV files found in {matches_dir}")

    sample_file = matches_dir / "all_matches.csv"
    if not sample_file.exists():
        sample_file = match_files[0]

    with sample_file.open("r", encoding="utf-8", newline="") as handle:
        header = next(csv.reader(handle))

    missing = REQUIRED_COLUMNS - set(header)
    if missing:
        raise ValueError(
            f"{sample_file.name} is missing columns: {', '.join(sorted(missing))}"
        )

    return len(match_files)


def print_manual_instructions(urls: list[str]) -> None:
    """Explain exactly how to recover from a failed download."""
    print("\nAutomatic download failed. Manual fallback:")
    for url in urls:
        print(f"  Download: {url}")
    print(f"  Save the zip as: {ARCHIVE_PATH}")
    print("  Then re-run: python -m src.download_data")
    print(f"  Or extract the CSV files directly into: {MATCHES_DIR}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-download and re-extract even if data already exists.",
    )
    args = parser.parse_args()

    ensure_directories()

    if not args.force and find_match_files(MATCHES_DIR):
        try:
            count = validate_data(MATCHES_DIR)
            print(f"Raw data already present: {count:,} match files in {MATCHES_DIR}")
            return 0
        except ValueError as exc:
            print(f"Existing data is incomplete ({exc}); re-downloading.")

    urls = candidate_urls()
    errors: list[str] = []

    for url in urls:
        try:
            print(f"Downloading {url} ...")
            download_file(url, ARCHIVE_PATH)
            extracted = extract_csv_members(ARCHIVE_PATH, MATCHES_DIR)
            count = validate_data(MATCHES_DIR)
            print(
                f"Done. Extracted {extracted:,} CSV files "
                f"({count:,} matches) into {MATCHES_DIR}"
            )
            return 0
        except (requests.RequestException, OSError, ValueError, zipfile.BadZipFile) as exc:
            errors.append(f"{url} -> {exc}")
            print(f"  Failed: {exc}")

    print_manual_instructions(urls)
    if errors:
        print("\nErrors:")
        for error in errors:
            print(f"  - {error}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
