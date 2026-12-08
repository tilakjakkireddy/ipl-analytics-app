# CricLens

Cricket analytics, ball by ball.

An end-to-end IPL (Indian Premier League) analytics project built with Python,
pandas, SQL, and Streamlit. Ball-by-ball data from Cricsheet is cleaned,
loaded into SQLite, summarised with SQL and pandas, and shown in an
interactive dashboard. Includes a chase win-probability model trained on
historical 2nd innings.

[![Live app](https://img.shields.io/badge/live%20app-streamlit.io-blue)](PLACEHOLDER-LIVE-APP-LINK)

## One-paragraph pitch

The CricLens app turns Cricsheet ball-by-ball IPL data (2008–2026) into a
portfolio-quality sports analytics dashboard. Every number is computed from
historical data — no invented stats, no scraping of sites that forbid it, and
full transparency about what the models can and cannot do. It includes a match
preview with likely XIs and player cards, a win predictor with a calibrated
chase win-probability model, and honest model assessment (including where the
models fall short).

## Features

- **Match Preview:** pick two teams and a venue (or “All stadiums”); see
  head-to-head records (overall and at-venue), venue scoring and toss trends,
  recent form, likely XIs you can customise, 22 player cards with context
  stats, and key batter-vs-bowler matchups.
- **Win Predictor:** live chase win probability (enter target, score, overs,
  wickets), historical replay with win-probability curves and wicket markers,
  and pre-match historical context (H2H, form, venue numbers).
- **Team Analysis:** season record, toss impact, home vs away, season trend.
- **Player Analysis:** partial-name search, batting/bowling view, season trend,
  phase profile.
- **Player Compare:** two players side by side with normalised batting and
  bowling radars.
- **Matchups:** batter-vs-bowler lookup with sample-size badges.
- **Venue Analysis:** venue scoring, chase rates, toss trend.
- **Phase Analysis:** powerplay/middle/death for a player or team.
- **About / Methodology:** definitions, reliability thresholds, advantage
  rules, data credits, and model limitations.

## Live app (placeholder)

Replace `PLACEHOLDER-LIVE-APP-LINK` with your Streamlit Cloud URL.

## Screenshots (placeholders)

Add five screenshots under `docs/screenshots/`:

1. `docs/screenshots/01_match_preview.png` — Match Preview page
2. `docs/screenshots/02_win_predictor.png` — Win Predictor page
3. `docs/screenshots/03_player_cards.png` — Player cards with context stats
4. `docs/screenshots/04_matchups.png` — Batter-vs-bowler matchups dashboard
5. `docs/screenshots/05_about.png` — About / Methodology page

## Architecture

```mermaid
graph TD
    A[Cricsheet CSVs] -->|download| B[data/raw/ matches]
    B -->|clean| C[data/clean/ ipl_ball_by_ball.csv]
    C -->|build| D[data/ipl.db analytics SQLite]
    D -->|build| E[data/app/ipl_app.db compact app DB]
    B -->|build player profiles| F[data/players/ player_profiles.csv]
    F --> E
    E -->|read only| G[src.metrics / src.preview]
    G -->|cached| H[app/ Streamlit pages]
    I[data/squads/ squad_override.csv] -->|override XI pool| G
    J[models/ chase_win_probability.joblib] -->|win probability| H[Win Predictor]
    style A fill:#e1f5e1
    style E fill:#e3f2fd
    style H fill:#fff3e0
```

## Tech stack

| Layer | Technology |
|-------|-----------|
| Language | Python 3.10 |
| Data processing | pandas 2.2.3 |
| Database | SQLite (SQLAlchemy 2.0.36) |
| App framework | Streamlit 1.41.1 |
| Charts | Plotly 5.24.1 |
| ML | scikit-learn 1.5.2 (joblib 1.6.0) |
| Images | Pillow 11.3.0 |
| Testing | pytest 8.3.4 + Streamlit AppTest |
| Notebooks | Jupyter 1.1.1 |
| HTTP | requests 2.32.3 |

## Data pipeline

```powershell
# 1. Download Cricsheet IPL ball-by-ball CSVs into data/raw/matches/
python -m src.download_data

# 2. Generate docs/data_exploration.md from the raw data
python -m src.explore_data

# 3. Clean the data into data/clean/ipl_ball_by_ball.csv
#    and generate docs/cleaning_report.md
python -m src.clean_data

# 4. Build the SQLite analytics database (data/ipl.db)
#    and generate docs/database_schema.md
python -m src.build_database

# 5. Run all 25 SQL queries and write docs/sql_results.md
python -m src.run_queries

# 6. Build the compact, git-tracked app dataset (data/app/ipl_app.db)
python -m src.build_app_data

# 7. Resolve player full names and free photos (build-time; needs network)
python -m src.build_player_profiles

# 8. Train the chase win-probability model (models/)
python -m src.train_model

# 9. Run the tests
python -m pytest
```

## How to run locally (Windows PowerShell)

```powershell
# 1. Create and activate a Python 3.10 virtual environment
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1

# If activation is blocked by ExecutionPolicy, run this once per session:
# Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass

# 2. Install dependencies (only what is in requirements.txt)
python -m pip install -r requirements.txt

# 3. Create your local environment file (optional)
Copy-Item .env.example .env

# 4. Run the app
streamlit run app/streamlit_app.py
```

Open <http://localhost:8501>. The app reads only `data/app/ipl_app.db`,
`models/`, and `data/players/` at runtime — it never reads `data/ipl.db`,
`data/raw/`, or `data/clean/`.

## How to run tests

```powershell
python -m pytest
```

All tests must pass before committing. The suite includes AppTest smoke tests
that load every Streamlit page without exceptions.

## Project structure

```
src/        reusable Python code (download, load, clean, explore, database,
            metrics, preview, model data, model training)
app/        Streamlit app: entrypoint, theme, cached data access, views
sql/        SQL analysis queries (25 queries in 5 files)
notebooks/  exploratory notebooks
tests/      pytest tests, including AppTest page smoke tests
docs/       exploration, cleaning, schema, metric, SQL result, and model card
data/raw/   downloaded raw data (git-ignored)
data/clean/ cleaned datasets (git-ignored)
data/squads/ squad override CSV (git-tracked; edit to update teams after auction)
data/ipl.db full analytics database (git-ignored; rebuild from clean CSV)
data/app/   compact app database (tracked by git; 27 MB)
models/     trained chase win-probability model (tracked by git; 0.21 MB)
```

## Model summary (honest numbers)

**Chase win-probability model** (gradient boosting, calibrated with isotonic
regression on validation data, monotonic constraints):

| Metric | Test seasons (2025–2026) |
|--------|-------------------------|
| Log loss | 0.4939 |
| Brier score | 0.1497 |
| Accuracy | 0.8009 |
| ROC-AUC | 0.8845 |

- Model size: 0.21 MB (under 5 MB budget)
- sklearn version: 1.5.2 (stored in model metadata)
- Splits: train ≤2022, val 2023–2024, test ≥2025 (by match and season, never by row)
- Monotonic constraints: more runs needed / fewer wickets / fewer balls left
  never raise chase win probability
- Calibration: test-set table shows chasing teams win **more often than
  predicted** in 2025–26 (e.g. bin 1 predicts 4% → actual 11%); probabilities
  are approximate, not precisely calibrated

**Pre-match estimate** (Elo-style team rating, walk-forward audited):

| Period | Matches | Accuracy | AUC | Beats coin flip? |
|--------|---------|----------|-----|------------------|
| 2010–2014 | 342 | 0.5497 | 0.5691 | Yes |
| 2015–2019 | 295 | 0.5458 | 0.5643 | Yes |
| 2020–2024 | 338 | 0.4704 | 0.4777 | No |
| 2025–2026 | 144 | 0.4861 | 0.4705 | No |

Overall weighted accuracy: 0.5165 (coin flip = 0.5000). The Elo rating adds no
meaningful predictive information on recent seasons — the Pre-match tab shows
historical context (H2H, form, venue) with no win percentage, labelled “hard to
predict”. See `docs/model_card.md` for full details.

## Limitations and future work

- **No toss, venue, or player information** in chase model features — only
  chase state (runs needed, balls left, wickets, run rates).
- **Small test sample:** only 142 matches (16,306 balls) across two test
  seasons.
- **Pre-match Elo not predictive** on recent seasons (below coin flip).
- **Calibration imperfect** at low win probabilities.
- **2027 auction squad update:** after the auction, edit
  `data/squads/squad_override.csv` with canonical team and Cricsheet player
  names to replace the automatic XI pool. No code change needed; commit the CSV
  so Streamlit Cloud sees it.
- **Auto-update pipeline:** future work could add a scheduled job that
  re-downloads Cricsheet data, rebuilds the compact app database, retrains the
  win-probability model, and redeploys — all without code changes.

## Data source

Ball-by-ball IPL data from [Cricsheet](https://cricsheet.org/downloads/),
used under the Cricsheet data licence. Raw data is not committed to git;
re-download it with `python -m src.download_data`.

Player full names and photos come from Wikidata (Cricinfo player ID `P2697`),
Wikipedia article lead images, and Wikimedia Commons (free licences only).
Image licences vary; each photo links to its Commons file page.

## License

This is an independent learning project for portfolio purposes. Independent project. Not affiliated with or endorsed by the BCCI or the IPL. For learning and analysis only, not betting advice.
