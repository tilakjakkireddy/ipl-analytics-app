# Learning Notes

## Phase 1 - Setup, data download, exploration, and cleaning

### What was built

- A Python 3.10 virtual environment (`.venv`) and a pinned `requirements.txt`
  with pandas, plotly, streamlit, SQLAlchemy, scikit-learn, python-dotenv,
  jupyter, requests, and pytest.
- The project folder structure: `src/`, `app/`, `sql/`, `notebooks/`, `tests/`,
  `docs/`, `data/raw/`, and `data/clean/`.
- `.env.example` for local configuration, an updated `.gitignore`, and a
  starter `README.md`.
- `src/download_data.py`: downloads the Cricsheet men's IPL CSV2 archive,
  extracts it into `data/raw/matches/`, validates the columns, and prints
  manual recovery instructions if the download fails.
- `src/data_loader.py`: loads either `all_matches.csv` or the per-match CSVs,
  reading `ball` and `actual_delivery` as text.
- `src/explore_data.py`: profiles the raw data and writes
  `docs/data_exploration.md`.
- `src/cleaning_rules.py` and `src/clean_data.py`: standardize team and venue
  names, fix dtypes, handle structural nulls, add derived columns, validate the
  result, and write `data/clean/ipl_ball_by_ball.csv` plus
  `docs/cleaning_report.md`.
- `tests/conftest.py` and `tests/test_clean_data.py`: 8 pytest tests covering
  mappings, text ball labels, nulls, dtypes, derived metrics, duplicate
  removal, canonical names, and the generated dataset.

### Why it was built this way

- Raw data stays untouched in `data/raw/`, while cleaning writes a separate
  file in `data/clean/`. This makes the pipeline reproducible and lets me rerun
  cleaning without downloading again.
- Downloading and cleaning are separate scripts with clear responsibilities.
  Each script can be run on its own and prints what it is doing.
- The raw Cricsheet data has structural nulls, not random missing values.
  Blank extras mean zero, and blank wicket/fielder columns mean the event did
  not happen, so filling with meaningful defaults is safer than dropping rows.
- `ball` is an `over.delivery` label. Reading it as a float turns `0.10` into
  `0.1` and creates false duplicate keys, so it is kept as text and split into
  numeric over and delivery columns.
- Team and venue mappings live in one rules module so the cleaning code, tests,
  and reports use the same definitions.

### Key concepts

- Virtual environments and pinned dependencies for reproducibility.
- pandas dtypes: `string`, `int64`, `bool`, `datetime64[ns]`, and why CSV
  round-trips may turn `string` back into `object`.
- Structural missing values vs. genuinely missing data.
- Categorical standardization with explicit mapping dictionaries.
- Parsing a composite sports label (`over.delivery`) without losing precision.
- Derived features: `season_year`, `over_number`, `delivery_in_over`,
  `actual_delivery_in_over`, `is_super_over`, `is_wicket`, `total_runs`,
  `is_wide`, and `is_no_ball`.
- Data validation with assertions and pytest fixtures.
- Idempotent downloads: skip existing data unless `--force` is used.

### Dataset result

- 295,732 deliveries from 1,243 matches.
- 19 seasons, 2008-04-18 to 2026-05-31.
- 19 raw team labels -> 15 canonical franchises.
- 60 raw venue labels -> 36 canonical venues.
- 3,787,556 null cells -> 0.
- 8 tests passing.

### Interview questions

**1. Why keep raw and clean data in separate folders?**

Raw data is the source of truth and should never be edited. Keeping it
separate means I can audit where every value came from, rerun the cleaning
pipeline after a rule change, and reproduce the clean dataset without
downloading again. It also makes bugs easier to trace: if a value is wrong,
I can compare the raw row with the cleaned row.

**2. Why store the `ball` column as text instead of a float?**

`ball` is an `over.delivery` label, not a decimal number. For example, `0.10`
means the 10th delivery of the first over, while `0.1` means the 1st. As a
float, both become `0.1`, which loses a delivery and creates false duplicate
keys. Storing it as text preserves the label, and I derive numeric
`over_number` and `delivery_in_over` columns for analysis.

**3. How do you handle missing values in ball-by-ball cricket data?**

First I classify them. In Cricsheet, blank extras mean zero runs of that type,
and blank wicket/fielder columns mean the event did not happen. Those are
structural nulls, so I fill them with 0, `False`, or `"none"` depending on the
column. I check that required identifiers and dates have no nulls, and I do not
drop rows just because optional event columns are blank. Finally, I validate
that the cleaned file has zero null cells and no duplicate delivery keys.

## Phase 2 - Database and SQL analysis

### What was built

- **Cleaning audit:** checked every null fill and franchise mapping. Blank
  extras genuinely mean zero, blank wicket/fielder fields mean the event did
  not happen, and Deccan Chargers, Sunrisers Hyderabad, Pune Warriors, and
  Rising Pune Supergiant are correctly kept separate. The audit is now
  section 10 of `docs/cleaning_report.md`.
- **Venue aliases:** match-info files use 23 extra ground spellings, so they
  were added to `src/cleaning_rules.py`. `OUTsurance Oval` was renamed to its
  current name, `Mangaung Oval`.
- `src/match_info.py`: parses the 1,243 `*_info.csv` files into a match table
  with season, date, venue, city, teams, toss, winner, result, and method.
- `src/build_database.py`: builds `data/ipl.db` with five tables
  (`matches`, `deliveries`, `teams`, `venues`, `players`), primary keys,
  a foreign key from deliveries to matches, and indexes on the columns used by
  the analyses. It also writes `docs/database_schema.md`.
- `sql/`: 25 business-question queries in five files, from simple leaderboards
  to phase analysis and head-to-head records. The queries use 21 CTEs and 8
  window-function queries.
- `src/run_queries.py`: runs every query, writes `docs/sql_results.md` with the
  first 10 rows of each result, and checks known facts such as 1,243 matches
  and Virat Kohli's place among the top run scorers.
- `src/build_app_data.py`: creates `data/app/ipl_app.db`, a compact database
  with integer IDs and only dashboard columns. It is 21.2 MB, under the 50 MB
  deployment budget, and is tracked by git while the full database stays
  ignored.
- `tests/test_database.py`: 8 new tests for result parsing, delivery flags,
  team and player aggregates, row counts, foreign keys, duplicate match IDs,
  canonical names, and the compact app dataset.

### Why it was built this way

- The ball-by-ball CSV has no toss, winner, or city, so match facts come from
  the Cricsheet info files instead of being guessed.
- SQLite is a real SQL engine that needs no server, which makes it easy to run
  and easy to deploy. The SQL files are plain `.sql`, so the same queries can
  be reused in any database later.
- The full database is optimized for analysis (readable names), while the app
  database is optimized for size (integer IDs and small dtypes). Keeping them
  separate avoids slowing down analysis to save a few megabytes.
- A generated database should never be the source of truth, so `data/ipl.db` is
  git-ignored and can be rebuilt from the clean CSV and match-info files.
- Sanity checks turn "the query ran" into "the query ran and the numbers make
  sense", which is important for a portfolio project.

### Key concepts

- Relational schema design: primary keys, foreign keys, lookup tables, and
  indexes.
- SQLite specifics: foreign keys are off by default (`PRAGMA foreign_keys=ON`),
  and `INTEGER PRIMARY KEY` is an alias for the rowid.
- SQL aggregation with `CASE WHEN`, `HAVING`, and conditional sums.
- Common table expressions (CTEs) for readable multi-step queries.
- Window functions: `RANK()`, `ROW_NUMBER()`, `SUM() OVER`, and moving averages.
- Sports metric definitions:
  - Strike rate = runs / balls faced x 100 (wides excluded).
  - Economy = runs conceded / legal balls x 6 (byes and leg-byes excluded).
  - Dot-ball % = legal balls with zero bowler runs / legal balls.
  - Boundary % = boundary runs / total runs, or boundaries / balls faced.
  - Phase split = powerplay (overs 1-6), middle (7-15), death (16-20).
- Deployment data budgeting: GitHub's 100 MB file limit, Streamlit Cloud's
  memory limit, integer downcasting, lookup normalization, and `VACUUM`.

### Dataset result

- 1,243 matches, 295,732 deliveries, 15 teams, 36 venues, 807 players.
- Full analytics database: 45.6 MB (git-ignored).
- Compact app database: 21.2 MB (tracked by git).
- 25 SQL queries, 21 CTEs, 8 window-function queries.
- All 8 SQL sanity checks pass.
- 16 pytest tests passing.

### Interview questions

**1. Why use a separate match table instead of putting toss and winner
columns on every delivery row?**

Toss, winner, venue, and date are properties of a match, not of a ball. Storing
them once in `matches` avoids repeating the same values on hundreds of delivery
rows, prevents update anomalies, and keeps the database normalized. The
`deliveries` table then stores only ball-level facts and joins to `matches` on
`match_id`. This is the same one-to-many pattern as customers and orders.

**2. What is the difference between `RANK()` and `ROW_NUMBER()`?**

Both assign a position inside a window. `ROW_NUMBER()` always gives a unique
number (1, 2, 3...) even when values tie. `RANK()` gives tied rows the same
rank and then skips numbers (1, 1, 3), which is correct when I want "top three
teams" and ties should share a place. I used `RANK()` for season leaderboards
and `ROW_NUMBER()` to pick exactly one best bowling spell per innings.

**3. Why is the app database smaller than the analytics database?**

The analytics database keeps readable text labels and every analysis column so
queries are easy to write and audit. The app database is built for deployment:
it replaces names with small integer IDs, keeps only dashboard columns, uses
1- and 2-byte integers, and runs `VACUUM`. That cut the file from 45.6 MB to
21.2 MB without losing any matches or deliveries. The trade-off is that app
queries must join lookup tables to show names.

---

## Phase 3 - Correct match outcomes, metrics library, and analysis notebook

### What was built

- Fixed match outcomes using Cricsheet's `eliminator` field:
  - `result_type` is now `normal`, `tie_so`, or `no_result`.
  - `winner` now includes super-over winners.
  - New `margin_type` column (`runs`, `wickets`, `super_over`, `none`) so the
    margin number is no longer ambiguous.
- Excluded `no_result` matches from every win-percentage denominator in the
  SQL queries and in the metrics library.
- Rebuilt `data/ipl.db` and `data/app/ipl_app.db` with the new columns.
- Added `src/metrics.py`, a reusable library of 11 DataFrame-returning
  functions plus safe arithmetic helpers.
- Added `docs/metrics_definitions.md` documenting every formula and threshold.
- Added `tests/test_metrics.py` (12 tests) covering totals, known player
  values, hand-made formula checks, phase sums, and divide-by-zero safety.
- Built and executed `notebooks/02_analysis.ipynb` with 9 analysis sections,
  Plotly charts, and 17 computed insights (0.44 MB, under the 5 MB limit).
- Wrote `docs/insights.md` with the top 10 plain-language findings.

### Why it was built that way

- A tied match is not a "no winner". Cricsheet stores the super-over winner in
  a separate `eliminator` key, so reading only `winner` made 16 real results
  disappear. Splitting `result_type` from `margin_type` keeps "how it was
  decided" separate from "by how much", which is easier to query and plot.
- No-result matches have no winner, so including them in the denominator would
  make every team's win rate look worse. Using decided matches is the standard
  cricket convention.
- The notebook imports `src/metrics.py` instead of writing SQL inline so the
  same logic powers the notebook, the tests, and the future Streamlit app.
  One definition, one place to fix.
- Rate metrics return `None` (SQL uses `NULLIF`) instead of dividing by zero,
  so small samples show as missing rather than `inf`.

### Key concepts

- Outcome modeling: separating `result_type` (normal / super over / no result)
  from margin, and defining the denominator explicitly.
- Cricket scoring rules: wides are not balls faced, no-balls are; byes and
  leg-byes are not charged to the bowler; run outs and retired hurt are not
  bowler wickets.
- Phase splits: powerplay (1-6), middle (7-15), death (16-20).
- Safe division with `NULLIF` in SQL and `safe_divide` in Python.
- Threshold-filtered leaderboards (`min_balls`) to avoid tiny-sample leaders.
- Notebook reproducibility: executing with `nbconvert` and committing outputs.

### Dataset result

- 1,243 matches: 1,218 normal, 16 super-over, 9 no-result.
- 1,234 decided matches used for win percentages.
- 29 pytest tests passing; 13 SQL sanity checks passing.
- Key numbers: Kohli 9,346 runs; Chahal 233 wickets; Rohit 7,331 runs;
  GT best all-time win rate 61.04%; fielding-first toss winners win 54.39%.

### Interview questions

**1. Why exclude no-result matches from a win percentage, and how do you treat
a super-over tie?**

A win percentage answers "when a result was possible, how often did this team
win?" An abandoned match has no winner, so counting it in the denominator
punishes both teams for the weather. I therefore divide wins by decided matches
only. A tied match that goes to a super over does have a winner, recorded in
Cricsheet's `eliminator` field, so it counts as a normal win and loss. I keep
`result_type = 'tie_so'` so I can still report how many matches went to a super
over without distorting the win rate.

**2. Why use `NULLIF` in SQL and a `safe_divide` helper in Python?**

A rate metric like strike rate is `runs / balls x 100`. If a player faced zero
balls, plain division either errors or returns infinity/NaN. `NULLIF(balls, 0)`
turns the denominator into `NULL`, so SQL returns `NULL` instead of failing.
The Python `safe_divide` does the same and returns `None`. This keeps small
samples visible as "no value" instead of letting an infinite number win a
leaderboard.

**3. Why put metrics in a module instead of writing SQL directly in the
notebook?**

If the notebook, the tests, and the app each write their own SQL, the same
metric can drift into three slightly different definitions. A single module
means strike rate, economy, and phase boundaries are defined once and tested
once. It also makes the notebook readable: each cell is a function call plus a
chart, not 40 lines of SQL, so a reviewer can see the analysis logic quickly.
