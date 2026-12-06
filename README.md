# IPL Analytics App

An end-to-end IPL (Indian Premier League) analytics project built with Python,
pandas, SQL, and Streamlit. The goal is a portfolio-quality sports analytics
app: ball-by-ball data -> clean dataset -> SQL analysis -> interactive dashboard.

## Status

Phase 1: setup, data download, exploration, and cleaning.
Phase 2: SQLite database, 25 SQL analyses, and a compact app dataset.
Phase 3: corrected match outcomes, metrics library, and analysis notebook.
Phase 3b: data-driven match-preview engine and aggregate tables.
Phase 4: Streamlit app with match preview, team/player/venue/phase analysis,
player compare, matchups, and methodology pages.
Phase 4b: full player names and photos, matchup dashboard, "All stadiums"
preview mode, and mobile UI polish.
Phase 4c: venue-specific head-to-head fix and legal photo coverage improvements
(Wikipedia lead images, strict Commons search, local overrides).
Phase 5 (next): Win Predictor.

## Run the app (Windows PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1
python -m streamlit run app/streamlit_app.py
```

Open <http://localhost:8501>. The app reads only
`data/app/ipl_app.db` through `src/metrics.py` and `src/preview.py`.

## Setup (Windows PowerShell)

```powershell
# 1. Create and activate a Python 3.10 virtual environment
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1

# If activation is blocked by ExecutionPolicy, run this once per session:
# Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass

# 2. Install dependencies (only what is in requirements.txt)
python -m pip install -r requirements.txt

# 3. Create your local environment file (optional for Phase 1)
Copy-Item .env.example .env
```

## Data pipeline

```powershell
# Download Cricsheet IPL ball-by-ball CSVs into data/raw/matches/
python -m src.download_data

# Generate docs/data_exploration.md from the raw data
python -m src.explore_data

# Clean the data into data/clean/ipl_ball_by_ball.csv
# and generate docs/cleaning_report.md
python -m src.clean_data

# Build the SQLite analytics database (data/ipl.db)
# and generate docs/database_schema.md
python -m src.build_database

# Run all 25 SQL queries and write docs/sql_results.md
python -m src.run_queries

# Build the compact, git-tracked app dataset (data/app/ipl_app.db)
python -m src.build_app_data

# Resolve player full names and free photos (build-time; needs network)
python -m src.build_player_profiles

# Run the tests
python -m pytest
```

### Player photos

Photos come from Wikidata/Wikimedia (free licences only) and are cached during
the build. To use your own photo for a player, save it as
`data/players/images/<player_key>.jpg` (or `.png` / `.webp`) and re-run
`python -m src.build_player_profiles`. The script resizes it to at most 300 px
and copies it to `app/static/players/`. Local files are never committed; the
small resized copy is. Photo coverage and the wrong-person sample are written to
`docs/player_profiles.md`.

If the automatic download fails, the script prints the exact URL to download.
Place the zip in `data/raw/` and re-run the script, or extract the CSVs into
`data/raw/matches/` manually.

## Project structure

```
src/        reusable Python code (download, load, clean, explore, database, metrics, preview)
app/        Streamlit app: entrypoint, theme, cached data access, and views
sql/        SQL analysis queries (25 queries in 5 files)
notebooks/  exploratory notebooks
tests/      pytest tests, including AppTest page smoke tests
docs/       exploration, cleaning, schema, metric, and SQL result reports
data/raw/   downloaded raw data (git-ignored)
data/clean/ cleaned datasets (git-ignored)
data/ipl.db full analytics database (git-ignored)
data/app/   compact app database (tracked by git)
```

## Data source

Ball-by-ball IPL data from [Cricsheet](https://cricsheet.org/downloads/),
used under the Cricsheet data licence. Raw data is not committed to git;
re-download it with `python -m src.download_data`.

## Documentation

- `docs/data_exploration.md` - raw data profile and quality findings
- `docs/cleaning_report.md` - before/after cleaning summary
- `docs/database_schema.md` - SQLite tables, keys, indexes, and validation
- `docs/sql_results.md` - 25 SQL analyses with result previews
- `docs/app_data.md` - compact deployment dataset and size budget
- `LEARNING_NOTES.md` - phase-by-phase learning log
