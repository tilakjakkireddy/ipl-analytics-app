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
