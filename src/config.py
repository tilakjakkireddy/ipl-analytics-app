"""Central paths and environment configuration for the project.

All paths are resolved from the project root so scripts behave the same no
matter which directory they are launched from.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Load optional local settings. .env is git-ignored and never printed.
load_dotenv(PROJECT_ROOT / ".env")


def _resolve_path(env_var: str, default: Path) -> Path:
    """Return an absolute path from an env var, or the default."""
    value = os.getenv(env_var)
    if not value:
        return default
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = _resolve_path("DATA_RAW_DIR", DATA_DIR / "raw")
CLEAN_DIR = _resolve_path("DATA_CLEAN_DIR", DATA_DIR / "clean")

MATCHES_DIR = RAW_DIR / "matches"
ARCHIVE_PATH = RAW_DIR / "ipl_male_csv2.zip"
CLEAN_DATA_PATH = CLEAN_DIR / "ipl_ball_by_ball.csv"

DOCS_DIR = PROJECT_ROOT / "docs"
EXPLORATION_DOC = DOCS_DIR / "data_exploration.md"
CLEANING_DOC = DOCS_DIR / "cleaning_report.md"


def ensure_directories() -> None:
    """Create the folders the pipeline writes to."""
    for path in (RAW_DIR, CLEAN_DIR, MATCHES_DIR, DOCS_DIR):
        path.mkdir(parents=True, exist_ok=True)
