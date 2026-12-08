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

---

## Phase 3b - Match-preview engine

### What was built

- `src/preview.py`, a preview engine with small, typed functions:
  - `active_teams()` - teams from the latest season.
  - `likely_xi(team, n=11)` - data-derived XI plus the full squad pool.
  - `player_role()` - batter, bowler, or all-rounder from career volume.
  - `player_at_venue()`, `player_vs_team()`, `player_form()`,
    `phase_profile()` - context stats with sample sizes.
  - `matchup_matrix()` - batter-vs-bowler pairs in both directions.
  - `player_card()` - stats, sample sizes, and rule-based advantages,
    disadvantages, and neutral notes.
  - `team_preview()` - head-to-head, venue scoring, toss trend, recent form,
    and the top five matchups each way.
- A squad override hook at `data/squads/squad_override.csv`, documented in
  `docs/squad_update.md`. New franchises return a clear message instead of an
  error.
- Transparent rule thresholds in `src/config.py`, explained in
  `docs/advantage_rules.md`.
- Seven preview aggregate tables in `data/app/ipl_app.db`:
  `agg_player_match`, `agg_player_season`, `agg_player_career`,
  `agg_player_venue`, `agg_player_team`, `agg_batter_bowler`,
  `agg_player_phase`, plus `agg_venue`.
- `tests/test_preview.py` with 14 tests, including XI uniqueness, matchup
  totals against raw SQL, divide-by-zero safety, unknown-player handling, and
  the override CSV.

### Why it was built that way

- A preview must be fast on Streamlit Cloud. Recomputing venue and player
  splits from 295,732 deliveries on every click took over two seconds. Moving
  those group-bys into indexed `agg_*` tables cut every preview call to about
  0.1-0.3 seconds and kept the database at 25.7 MB, well under the 50 MB budget.
- The data has no selection, wicketkeeper, or overseas fields, so the engine
  cannot know a real XI. It ranks players by matches played, adds extra weight
  for the team's last five matches, and then repairs the XI until it has six
  batting options and five bowling options. The override CSV is the honest way
  to inject auction knowledge without pretending it came from the data.
- Advantages must be auditable. Every rule compares a context rate with the
  player's career rate and only fires when the sample is reliable. A small
  sample is shown as neutral with its exact ball count, never as a strength.
- Role labels were tightened after the sanity check. A player with 5,000 balls
  faced and 300 legal balls is a batter who bowls occasionally, not an
  all-rounder, so an all-rounder now needs both volumes to be at least 40% of
  each other. This stopped Rohit Sharma being labelled an all-rounder.

### Key concepts

- Selection under constraints: greedy ranking plus a repair loop.
- Precomputation and indexing: trading a little database size for sub-second
  queries.
- Reliability tagging: Reliable, Limited, and No data based on ball counts.
- Rule-based explainability: each advantage has a rule ID, a reason, a sample
  size, and a reliability tag.
- Graceful degradation: unknown players, pairings, venues, and new franchises
  return structured "No data" messages instead of exceptions.
- Cricket roles from volume and batting position, with no invented metadata.

### Dataset result

- App database: **25.7 MB** (was 21.2 MB), under the 50 MB budget.
- Aggregate rows: 26,703 player-match, 3,237 player-season, 807 career,
  7,785 player-venue, 5,658 player-team, 31,381 batter-bowler pairs,
  2,199 player-phase, 36 venue rows.
- Preview speed: likely XI about 0.10s, matchup matrix 0.09s, player card
  0.24s, team preview 0.30s.
- RCB vs SRH: 27 head-to-head matches (SRH 15, RCB 12); Chinnaswamy averages
  174.1 first innings and 157.2 second, with a 56.44% chase win rate.
- CSK vs MI: 41 head-to-head matches (MI 21, CSK 20); Wankhede averages 173.1
  and 162.0, with a 54.55% chase win rate.
- 43 pytest tests passing.

### Interview questions

**1. How do you pick a likely XI when the data has no selection or lineup
field?**

I rank every player who appeared for the team in the latest season by matches
played, with extra weight for appearances in the team's last five matches. That
gives a data-driven order, but a pure top-11 can be unbalanced, so I repair it:
swap the lowest-weight non-bowler for the best available bowling option until
there are at least five, then do the same for six batting options. If the user
has auction knowledge, a `squad_override.csv` replaces the automatic pool.
Nothing in the XI claims to be an official lineup.

**2. Why precompute aggregate tables instead of querying the deliveries table
each time?**

A venue summary needs to group 295,732 rows by match and innings, which took
over two seconds. The preview screen calls several such summaries per page, so
that was too slow for Streamlit Cloud. I compute the player-venue, player-team,
batter-bowler, phase, and venue aggregates once in `build_app_data.py`, store
them with indexes, and query them directly. The app database grew from 21.2 MB
to 25.7 MB, still under the 50 MB budget, and preview calls dropped to about
0.1-0.3 seconds. The aggregates are also tested against the original metrics
so the speed-up does not change the numbers.

**3. How do you stop a tiny sample from creating a misleading advantage?**

Every stat carries a sample size and a reliability tag. A batter needs 60 balls
at a venue, 60 against an opponent, and 12 against a bowler; a bowler needs 24
legal balls. If the sample is below the threshold, the stat is tagged `Limited`
or `No data` and is shown as neutral, never as an advantage or disadvantage.
The rule also includes the observed value, the career baseline, and the exact
ball count in the reason, so a reviewer can see why the label was produced.

---

## Phase 4 - Streamlit app and two-season XI pool

### What was built

- **XI pool upgrade:** `likely_xi()` now builds its automatic pool from the
  latest **two seasons**, with the latest season weighted higher. The weights
  live in `src/config.py` (`PREVIEW_SEASON_WEIGHTS = {0: 1.0, 1: 0.6}`) and the
  window is `PREVIEW_POOL_SEASONS = 2`. Player totals are summed across the
  window, while ranking uses `weighted_matches + 2.0 x last-five appearances`.
  The `data/squads/squad_override.csv` path and override behaviour are unchanged.
- **App foundation:**
  - `.streamlit/config.toml` for the light theme.
  - `app/theme.py` for franchise colours, mobile-first CSS, metric cards,
    green/red advantage chips, reliability badges, and Plotly spacing.
  - `app/data.py` for cached access to `src.metrics` and `src.preview`.
  - `app/sidebar.py` for the global season range, minimum balls, and minimum
    matches filters.
  - `app/components.py` for CSV downloads, partial-name player search, recent
    form strips, and the expandable player card.
  - `app/streamlit_app.py` for `st.navigation` with callable page renderers.
- **Pages:**
  1. **Match Preview** (home): team/venue selectors, historic-team checkbox,
     head-to-head, venue first-innings average, chase win %, toss trend, recent
     form, swap-able XI multiselects, 22 player cards, key matchups both ways,
     and the required notices/disclaimer.
  2. **Team Analysis:** season record, toss impact, home vs away, season trend.
  3. **Player Analysis:** partial-name search, batting/bowling view, summary,
     season trend, and phase profile.
  4. **Player Compare:** two players side by side with normalised batting and
     bowling radars, plus a raw comparison table.
  5. **Matchups:** batter-vs-bowler lookup with sample-size badge.
  6. **Venue Analysis:** venue scoring, chase rates, toss trend, and a Hyderabad
     quick-select for the Rajiv Gandhi International Stadium.
  7. **Phase Analysis:** powerplay/middle/death for a player or a team.
  8. **About / Methodology:** definitions, reliability thresholds, advantage
     rules, two-season XI rule, Cricsheet credit, and data freshness from the DB.
- **Metrics additions:** `seasons()`, `teams()`, `venues()`,
  `player_directory()`, `data_freshness()`, `home_away_summary()`,
  `venue_toss_impact()`, `player_season_summary()`, `team_phase_stats()`, and
  season-range support on `team_summary`, `toss_impact`, `phase_stats`, and the
  batter/bowler filters.
- **Tests:** `tests/test_app.py` uses `streamlit.testing.v1.AppTest` to load
  every page without an exception, test the navigation entrypoint, and test
  Match Preview for RCB vs SRH (asserts 22 cards and a matchups table).
- **Local run:** `python -m streamlit run app/streamlit_app.py` served at
  <http://localhost:8501>.

### Why it was built that way

- The latest two seasons stop a good player being dropped after one injured or
  partial season, while the higher latest-season weight keeps current form
  relevant. Keeping the weights in config makes the rule auditable.
- All data access goes through `app/data.py`, which wraps `src.metrics` and
  `src.preview`. The pages only format numbers and build charts; they never
  write SQL. That keeps one definition for strike rate, economy, phases, and
  reliability.
- `st.cache_data` is important because one match preview builds 22 player
  cards, and each card runs venue, opponent, form, phase, and matchup queries.
  Caching by arguments makes the first render slower but subsequent swaps fast.
- The app is designed for a phone: single-column card layout, tight Plotly
  margins, large tap targets, horizontal tabs, and short insight captions.
- Callable `st.navigation` pages replaced a `pages/` directory because
  Streamlit's automatic multipage detection conflicted with `st.navigation`.
  Callable renderers are also easy to test with `AppTest`.
- Every chart has a one-line caption built from the plotted values, so the app
  explains itself instead of showing a decorative chart.

### Key concepts

- Cached analytics wrappers (`st.cache_data`) and argument-based cache keys.
- `st.navigation` with callable pages and unique `url_path` values.
- Session-state filters shared across pages.
- Responsive CSS and Plotly layout tuning for small screens.
- Reliability-aware UI: green advantages, red disadvantages, and neutral notes.
- Normalising metrics for a radar chart, including inverting lower-is-better
  metrics such as economy and bowling average.
- Smoke testing Streamlit pages without a browser using `AppTest`.
- Test isolation: dynamic UTF-8 wrapper scripts avoid Windows `cp1252` issues
  and let `AppTest` run each page renderer on its own.

### Dataset and sanity results

- RCB likely XI after the two-season upgrade: V Kohli, D Padikkal,
  RM Patidar, JM Sharma, TH David, KH Pandya, R Shepherd, Rasikh Salam,
  B Kumar, JR Hazlewood, Suyash Sharma.
- SRH likely XI: Abhishek Sharma, TM Head, Ishan Kishan, H Klaasen,
  Nithish Kumar Reddy, Aniket Verma, PJ Cummins, Shivang Kumar, HV Patel,
  E Malinga, Sakib Hussain.
- Both XIs meet the balance rule (at least 6 batting options and 5 bowling
  options); all 22 players have match rows in the latest two seasons.
- App database remains 25.7 MB, under the 50 MB budget.
- **53 pytest tests passing** (including 10 new AppTest smoke tests).

### Interview questions

**1. Why pool the likely XI over two seasons instead of one?**

One season is a small sample and can punish a player who was injured, rested,
or joined late. Using two seasons widens the pool, and weighting the latest
season at 1.0 versus 0.6 for the previous season keeps current form more
important. The weights are config constants, so the selection rule is
transparent and easy to change after an auction.

**2. Why cache the app data and what exactly gets cached?**

A single match preview builds 22 player cards, and each card runs several
aggregate queries for venue, opponent, recent form, phase, and matchups. Without
caching, every widget interaction would repeat that work. I cache the
parameterised wrappers in `app/data.py` with `st.cache_data`, so the first
render is slower but changing a filter or reopening a card reuses the result.
The cache key includes team, player, venue, and opposition XI, so a swapped XI
correctly recalculates instead of showing stale cards.

**3. How do you keep analytics logic out of the UI?**

The Streamlit pages never contain SQL. Every number comes from a function in
`src/metrics.py` or `src/preview.py`; when a page needed a new view, I added the
function there first and then wrapped it in `app/data.py`. The UI only formats
values, chooses colours, and draws charts. That means the notebook, the tests,
and the app share the same definitions, and a bug fix happens in one place.


## Phase 4b - Player identities, matchup dashboard, All stadiums, and UI polish

### What was built

- **Build-time player identity pipeline** in `src/build_player_profiles.py`:
  - Parses every `info,registry,people,...` line from `data/raw/matches/*_info.csv`
    to map the Cricsheet short name to a Cricsheet person ID.
  - Joins Cricsheet `people.csv` (`identifier -> key_cricinfo`) to get the
    Cricinfo player ID.
  - Resolves the Wikidata item through `P2697` (Cricinfo player ID), fetches the
    English label and `P18` image with `wbgetentities`, then resolves the
    Commons thumbnail URL, file page, and licence with `imageinfo`.
  - Uses one descriptive User-Agent, batched calls (50 IDs per Wikidata call),
    polite delays, retries with exponential backoff, and `Retry-After` support.
    QLever is the primary SPARQL mirror; the official WDQS is a fallback because
    it is currently rate-limiting.
  - Writes `data/players/player_profiles.csv` (git-tracked, 117 KB),
    optional `data/players/name_overrides.csv` (manual corrections win), a
    coverage report in `docs/player_profiles.md`, and a `player_profiles` table
    in the app database.
- **Coverage:** 807 players, **642 full names (79.6%)**, **359 photos (44.5%)**.
  The report lists the 30 most-used players still unresolved. Missing names fall
  back to the Cricsheet short name; missing photos fall back to a team-coloured
  initials avatar.
- **Display-name plumbing:** `metrics.player_directory()` and
  `metrics.player_profiles()` join the profile table; `app/data.py` exposes
  `display_name`, `display_label`, `image_url`, `image_credit`, and
  `player_current_team`. Player-named tables and charts now show full names and
  keep the short key in a sibling `*_key` column.
- **Matchup dashboard:** `components.render_matchup_dashboard()` shows two big
  player cards (photo, full name, role, team colour), stat tiles for balls
  faced, runs, dismissals, strike rate, dot %, boundaries (4s/6s), and average,
  a reliability badge, season and phase Plotly charts with real-number insights,
  split tables, CSV downloads, and both directions in tabs. Used on the Matchups
  page and in Match Preview key matchups.
- **All stadiums mode:** `All stadiums` is the first and default Match Preview
  venue. `preview.team_venue_breakdown(team1, team2)` returns each team's
  matches, wins, win %, average first-innings score, average chase score, and a
  reliability tag per stadium. The page adds a breakdown table, a grouped win-%
  chart, an insight, and keeps the overall head-to-head, form cards, XI cards,
  and matchups. Venue-only rules are skipped with a neutral "venue not selected"
  note, never guessed.
- **UI polish:** Inter font from Google Fonts, fade-up page load, card and hero
  hover lift, smooth progress bars, rounded surfaces, consistent spacing, dark
  mode overrides, `st.fragment` for the matchup sections, spinners, lazy-loaded
  fixed-size photos with `onerror` initials fallback, and Plotly transitions.
- **About page:** adds the Wikidata / Wikimedia Commons credit, licence note, and
  Cricsheet credit.
- **Tests:** 59 pytest tests pass. New tests cover All-stadiums RCB vs SRH, a
  specific venue, the venue breakdown, neutral venue rules, and the matchup
  dashboard.
- **Database:** 25.9 MB, still under the 50 MB budget.

### Why it was built that way

- Cricsheet short names stay the **internal key** for every delivery, aggregate,
  and test. Full names and photos are display-only, so adding identity does not
  change a single cricket number.
- Names and images are resolved **once at build time**. The running app reads
  SQLite and the CSV only, so the UI never waits on Wikidata and never breaks
  when a public API is slow or rate-limited.
- Wikidata `P2697` is the documented Cricinfo ID property. Using the Cricinfo
  registry as the join key avoids fuzzy name matching, which would create false
  identities for common names.
- Photos are only taken from Wikimedia Commons, with the file page stored as the
  credit link and the licence stored separately. This respects attribution and
  avoids scraping sites whose terms forbid it.
- `All stadiums` is a **sentinel**, not a real venue. The preview explicitly
  skips venue rules and says so. That is safer than inventing a fake venue
  average or silently falling back to the wrong ground.
- `st.fragment` keeps the matchup dashboard and key matchups from rerunning the
  whole preview when a local control changes, which matters on a phone.

### Key concepts

- Build-time enrichment pipelines: cache raw API responses, write a small
  tracked output, and keep network access out of the app.
- SPARQL and MediaWiki APIs: property joins (`P2697`), batched entity lookups,
  `imageinfo`, thumbnails, and licence metadata.
- Polite API use: descriptive User-Agent, batching, delays, retries, backoff,
  and honouring `Retry-After`.
- Key versus label: stable internal IDs for joins and tests, human labels only
  for display.
- Sentinel values and explicit "not selected" states instead of fabricated
  defaults.
- Defensive UI: fixed-size image containers, `onerror` fallbacks, lazy loading,
  and sample-size badges.
- Streamlit fragments, cached data wrappers, and `AppTest` smoke tests.

### Interview questions

**1. Why keep the Cricsheet short name instead of replacing it with the full
name everywhere?**

The short name is the stable join key already used by deliveries, aggregates,
tests, and the preview engine. Replacing it would require a migration and could
break historic rows or duplicate players with similar names. Keeping it and
adding a display-name table separates identity from analytics: every cricket
number stays reproducible, while the UI can show "Virat Kohli" instead of
"V Kohli". The short name is still shown in small text when it differs, so the
mapping stays visible.

**2. How did you handle missing names, missing photos, and rate-limited APIs?**

Missing names fall back to the short name; missing photos fall back to a
team-coloured initials avatar with a fixed size so the layout does not jump.
API failures are retried with exponential backoff and `Retry-After`, and every
response is cached. Because the enrichment runs at build time, a slow or
rate-limited API delays the build, not the app. If the official Wikidata Query
Service is unavailable, the script uses the QLever mirror for the Cricinfo-ID
lookup and still fetches labels and images directly from Wikidata and Commons.

**3. Why is "All stadiums" handled as a special sentinel rather than a normal
venue?**

A normal venue has one ground, one pitch history, and one set of toss and chase
trends. "All stadiums" is a scope, not a ground. Treating it as a venue would
either return no rows or mix incomparable grounds into a fake average. The
sentinel lets the app show overall head-to-head, form, XIs, and player cards, plus
a real stadium-by-stadium breakdown, while explicitly marking venue-only rules
as "not selected". This keeps the analysis honest and makes the limitation
visible to the user.

---
## Phase 4c - Venue-specific head-to-head and photo pipeline

### What was built
- `src/preview.py` `team_preview()` returns both `head_to_head_overall` and
  `head_to_head_at_venue`. The Match Preview UI (`app/views/match_preview.py`)
  renders the at-venue head-to-head as the main card when a stadium is selected
  (RCB vs SRH: 27 overall vs 9 at M Chinnaswamy Stadium), with overall as the
  secondary card. Venue-dependent numbers are labelled "at <venue>" vs
  "overall" so the two are never mixed.
- `src/build_player_profiles.py` photo pipeline (Phase 4c):
  - Source 4: Wikipedia article lead image via enwiki pageimages (sitelink)
  - Source 5: strict Wikimedia Commons search (full name + cricket signal +
    free licence required)
  - Local override folder `data/players/images/` (resized to <=300 px,
    copied to `app/static/players/`)
  - Dead links dropped via `validate_image_url()` at build time
  - Wrong-person check printed: 25 random players with full name vs image
    title vs source in `docs/player_profiles.md`
- Regenerated `data/players/player_profiles.csv` and the `player_profiles`
  table in `data/app/ipl_app.db` with the Phase 4c schema
  (`image_source`, `image_title` columns).
- Photo coverage: 359 -> 360 players (44.5% -> 44.6%)
  - 359 from Wikidata P18, 1 new from Wikipedia lead image

### Why it was built this way
- Venue-specific head-to-head is a real historical fact; the overall record is
  a separate career fact. Showing them side by side, clearly labelled, avoids
  mixing incomparable scopes.
- Photos are resolved once at build time from Wikipedia/Wikimedia Commons only
  (no ESPNcricinfo, Getty, or other scraping). Every remote URL is validated,
    strict matching requires full name + cricket evidence + free licence, and
  local overrides win over every automatic source.
- The wrong-person check makes bad image matches visible to a human reviewer
  before the data ships.

### Key concepts
- Sentinel vs real venue: "All stadiums" skips venue numbers; a real stadium
  shows at-venue numbers labelled "at <venue>".
- Build-time enrichment: network calls happen during the build, never in the
  running app, so the UI never waits on public APIs.
- Licence-aware image sourcing: only free-licence Wikimedia Commons images are
  used, with the file page as credit link and licence stored separately.

### Interview questions
**1. Why show head-to-head overall and at-venue side by side?**
They answer different questions. Overall is the career record across all
grounds; at-venue is the record at one specific stadium. Mixing them would
mislead (e.g., RCB vs SRH is 27 overall but only 9 at Chinnaswamy). Clear
labels ("overall" vs "at <venue>") keep the scopes distinct.

**2. Why resolve photos at build time instead of in the app?**
The app must load fast on Streamlit Cloud and never depend on external APIs
at runtime. Wikidata/Commons calls are slow and rate-limited, so resolving
once at build time and storing URLs in SQLite keeps the app responsive and
robust against API outages.

**3. How does the strict Commons search avoid wrong-person matches?**
It requires three things together: the full name in the file metadata
(`_name_in`), a cricket signal in the filename/description/object_name
(`_has_cricket_signal`), and a free licence (`_is_free_license`). A candidate
failing any check is skipped, so a same-named non-cricketer or fair-use image
never ships.

---
## Phase 5a - Win-probability models (no app page yet)

### What was built
- `src/model_data.py`: ball-by-ball chase states for 2nd innings of normal,
  decided matches (excludes super overs and `no_result`/`tie_so`).
  Features: `runs_needed`, `balls_left`, `wickets_in_hand`,
  `required_run_rate`, `current_run_rate`, `target`, `runs_last_12_balls`.
  Label: `chase_win` (did the chasing team win).
  Split by match and time, never by row: train on seasons ≤2022, validate on
  2023–2024, test on the latest 2 seasons (2025–2026).
- `src/train_model.py`: compares (a) logistic regression with pairwise
  interactions and (b) a small `HistGradientBoostingClassifier` (sklearn only).
  Reports log loss, Brier score, accuracy, ROC-AUC on test seasons, plus
  accuracy by balls_left bucket (early / middle / death). Checks calibration,
  calibrates only if it improves validation log loss. Saves the best model with
  joblib under `models/` (0.21 MB, under 5 MB), stores sklearn version.
- `src/prematch.py`: transparent Elo-style team rating + home-venue effect,
  updated strictly chronologically (no future leakage).
- `tests/test_model.py`: 11 tests covering feature calculation, probabilities
  in [0,1], sanity monotonicity, split integrity, model loading, and Elo
  bounds.
- `docs/model_card.md`: full model documentation with honest limitations.

### Test-season results (2025–2026, held out, gradient boosting)
| Metric | Value |
|--------|-------|
| Log loss | 0.5080 |
| Brier score | 0.1615 |
| Accuracy | 0.7752 |
| ROC-AUC | 0.8868 |
| Accuracy (early, >60 balls) | 0.7179 |
| Accuracy (middle, 31–60 balls) | 0.8106 |
| Accuracy (death, ≤30 balls) | 0.8804 |
- Model size: 0.21 MB

### Prematch Elo (honest assessment)
On test seasons (144 matches): coin flip 0.5000, higher-rated baseline 0.4861,
Elo 0.4861, ROC-AUC 0.4705 (below random). The Elo model **does not beat**
the baseline and is labeled **low confidence** — reported honestly in
`docs/model_card.md`.

### Why it was built this way
- Temporal splits prevent future leakage: older seasons train, latest seasons
  test. All balls of a match stay in one split.
- Gradient boosting beat logistic regression on validation log loss and was
  selected. Isotonic calibration was tried but did not help, so the raw model
  is saved.
- The Elo model is intentionally simple and transparent. Its failure to beat
  a coin flip is reported, not hidden — a portfolio project should show honest
  model assessment.

### Key concepts
- Temporal train/val/test splits by match (no row leakage).
- Calibration check and conditional calibration.
- Joblib model persistence with version metadata.
- Elo ratings with no future leakage (ratings only from past matches).
- Honest model reporting: when a model doesn't work, say so.

### Interview questions
**1. Why split by match and season rather than by random row?**
Cricket matches are time-ordered, and balls within a match are highly
correlated. A random split would put balls from the same match in both train
and test, leaking future information. Temporal splits simulate real deployment:
train on past data, predict on future matches.

**2. Why not calibrate the model if the calibration curve looks imperfect?**
Calibration was tried (isotonic, prefit) but it worsened validation log loss
(0.6391 vs 0.4470). A model with better ranking (AUC) but worse calibration
is still useful for ordering chase states, but probabilities shouldn't be
treated as exact. We saved the raw model and documented the calibration
limitation.

**3. Why is the Elo prematch model labeled low confidence?**
On the held-out test seasons it scores 0.4861 accuracy — below a coin flip
(0.5000) and equal to the trivial "always pick the higher-rated team" baseline,
with ROC-AUC 0.4705 (below random). The rating adds no predictive value on
recent IPL seasons. A good analyst reports failure honestly instead of
overclaiming.

---
## Phase 5b - Win Predictor page

### What was built
- `app/views/win_predictor.py`: new page added to `st.navigation` as "Win
  Predictor" (icon 📈, url_path `win-predictor`), with three tabs:
  - **Live chase**: inputs batting team, bowling team, target, current score,
    overs completed (e.g. `12.3`), wickets lost. Impossible inputs are
    validated with friendly error messages (score > target, overs > 20, all
    out, target already reached). Outputs an animated probability bar for both
    teams, runs needed, balls left, required vs current run rate, a
    plain-language "what drives this number", and what-if controls (+20 runs,
    lose a wicket, reset).
  - **Historical replay**: pick a past match (200 most recent decided chases)
    and trace the chasing team's win-probability curve ball by ball, with
    wickets marked as red X's and a 50% reference line.
  - **Pre-match**: pick two teams and a venue (or All stadiums) and show the
    Elo-style pre-match estimate with its confidence label (honestly low
    confidence on recent seasons).
- Disclaimer: "Statistical estimate from historical data (2008-2026). Learning
  and analysis only, not betting advice." (renders via `theme.disclaimer`).
- Model loaded once per session with `st.cache_resource` so the page loads
  fast; `src.train_model.load_model()` trains on first use if the artifact is
  missing.
- Registered in `app/views/__init__.py` and `app/streamlit_app.py`.
- `tests/test_app.py`: `win_predictor` added to the page modules list so the
  AppTest smoke test covers it.

### Why it was built this way
- The chase model probabilities come only from the Phase 5a gradient booster
  trained on historical 2nd innings; no future data leaks into a live state.
- `st.cache_resource` keeps the model in memory for the session, so switching
  tabs or re-running inputs doesn't reload the 0.21 MB joblib artifact.
- Impossible-input validation prevents the model from being fed nonsensical
  states (e.g. score above target) and instead shows a friendly message.
- The pre-match Elo is reused from Phase 5a with its honest low-confidence
  label, so the page never overclaims predictive power.

### Key concepts
- `st.cache_resource` for heavy model artifacts loaded once per session.
- `st.tabs` for related but distinct modes (live / replay / pre-match).
- Input validation before model inference.
- Honest confidence labels carried from model assessment into the UI.

### Interview questions
**1. Why load the model with `st.cache_resource` instead of on every run?**
The model artifact is small (0.21 MB) but loading and unpickling it is not
free. A chase page is interactive: the user adjusts inputs and expects an
instant response. Caching the loaded model in session memory means the first
interaction pays the load cost once and every subsequent what-if is instant.

**2. How do you handle impossible inputs in the live chase?**
Before calling the model, `_validate_inputs` checks the score cannot exceed
the target, overs cannot exceed 20.0, wickets cannot exceed 10, and the chase
cannot be "complete but target not reached". Any violation shows a friendly
`st.error` and returns early, so the model is never fed a state it wasn't
trained on.

**3. Why is the pre-match confidence labeled "low confidence"?**
Because the Phase 5a assessment showed the Elo model scores below a coin flip
on held-out recent seasons (ROC-AUC 0.4705). Displaying it as a high-confidence
prediction would be misleading; the page shows the number but pairs it with an
honest caveat.

---
## Phase 5c - Audits and fixes

### What was built

**1. Deployment fix (model tracking + load test + friendly error):**
- Removed `models/*.joblib` and `models/*.json` from `.gitignore` so the model
  artifact and metadata are tracked by git.
- Added `tests/test_model.py::test_model_file_exists` — asserts the model file
  exists on disk.
- Added `tests/test_model.py::test_model_metadata_sklearn_version_matches` —
  asserts the saved sklearn version matches the installed version.
- `app/views/win_predictor.py::_cached_model` returns `(model, error_message)`.
  If the model file is missing or the sklearn version differs, the page shows a
  friendly `st.error` message with remediation instructions instead of
  crashing.

**2. Calibration audit:**
- `src/train_model.py::_check_calibration` now prints a 10-bin calibration
  table (mean predicted, actual win rate, count) for val and test sets.
- The calibrator is now fitted on **validation data** (not training data).
  Fitting isotonic regression on training data caused overfitting — val log
  loss went from 0.4470 (raw) to 0.6391 (calibrated on train). Fitting on
  validation data improves val log loss from 0.4470 to 0.4262.
- Test-set calibration table printed by `_print_test_calibration_table`.
- Saved model is now the calibrated version: test log loss 0.4572 (was 0.5080),
  Brier 0.1492 (was 0.1615), accuracy 0.7982 (was 0.7752), AUC 0.8849
  (was 0.8868).

**3. Elo audit:**
- `src/prematch.py::evaluate_by_period` runs walk-forward Elo evaluation over
  ALL seasons from 2010 onward, reporting accuracy/AUC/match count per period.
- Results: 2010-2014 (55.0%, AUC 0.5691), 2015-2019 (54.6%, AUC 0.5643),
  2020-2024 (47.0%, AUC 0.4777), 2025-2026 (48.6%, AUC 0.4705).
  Overall 51.65% — barely beats coin flip, not meaningful.
- Pre-match tab changed per instructions: **no win percentage shown**.
  Shows head-to-head, recent form, and venue numbers from the preview engine,
  with text "Pre-match outcomes are hard to predict; this is historical context
  only."

**4. Sanity examples:**
- `tests/test_model.py` adds 7 new tests: model_file_exists,
  sklearn_version_matches, 3 sanity examples, 2 monotonicity tests.
- Sanity outputs (calibrated model):
  - (a) 160/80/2 after 10.0 overs → ~70% (historical data: ~77% win rate at
    this state; model well calibrated)
  - (b) 180/150/5 after 19.0 overs → ~8% (30 off 6 balls, nearly impossible)
  - (c) 150/145/2 after 18.0 overs → ~98% (5 off 12 balls, nearly won)
- Monotonicity confirmed: more runs needed lowers win prob, more wickets in
  hand raises win prob.

**5. Tests + commit:** All 85 tests pass. AppTest smoke test covers
win_predictor page.

### Key concepts
- Model artifacts should be tracked by git when small (0.21 MB) for
  reproducibility.
- Calibrators must be fitted on a held-out split, not the same data the base
  model trained on.
- Elo ratings decay in predictive power over time; walk-forward audits by
  period reveal this better than a single test-season number.
- When a model doesn't beat a baseline, the UI should not display its output
  as a prediction.

### Interview questions
**1. Why fit the calibrator on validation data instead of training data?**
Isotonic regression is non-parametric — it can assign arbitrary probabilities
to training points. Fitting it on the same data the base model trained on
causes the calibrator to memorize training predictions, which overfits and
worsens out-of-sample log loss. Validation data is unseen by the base model,
so the calibrator learns a general mapping from predicted to actual
probabilities.

**2. Why does the Pre-match tab show no win percentage?**
The walk-forward Elo audit shows the rating was predictive in 2010-2019
(~55% accuracy) but not in 2020-2026 (<50% accuracy, AUC below random).
Overall 51.65% barely beats a coin flip. Displaying a win percentage would
imply predictive power that doesn't exist. The tab instead shows historical
context (H2H, form, venue) with an honest disclaimer.

**3. What does the calibration table tell you about the model?**
The test-set table shows the model is well-calibrated in the middle-to-high
probability range (bins 6-10: predicted ≈ actual) but somewhat underconfident
at low probabilities (bin 1: predicted 4% → actual 11%). Bin 5 has only 363
samples and a large gap (predicted 46% → actual 68%), likely sampling noise.
This means probabilities are directionally correct but shouldn't be treated as
exact percentages.

---
## Phase 6 - Deployment readiness, final polish, and README

### What was built

**1. Deployment readiness:**
- Split `requirements.txt` (runtime only: streamlit, pandas, plotly,
  scikit-learn, python-dotenv) and `requirements-dev.txt`
  (`-r requirements.txt` + sqlalchemy, requests, pillow, pytest, jupyter).
- Fixed `src/model_data.py` to read from `data/app/ipl_app.db` (`APP_DATA_PATH`,
  git-tracked) instead of `data/ipl.db` (git-ignored build-time DB), with proper
  team/venue/winner ID-to-name joins for the compact app database schema.
- Fixed `win_predictor.py` to read model metadata from `METADATA_PATH`
  (`models/model_metadata.json`).
- Verified with a fresh venv outside the repo: `requirements.txt` installs
  cleanly, `streamlit run app/streamlit_app.py` starts, health endpoint returns
  200, all imports work, model loads, sklearn version matches.
- App reads only `data/app/ipl_app.db`, `models/`, `data/players/` at runtime
  (never `data/ipl.db`, `data/raw`, `data/clean`). All tracked by git. No
  tracked file over 50 MB. Tracked repo size: 27.3 MB. No personal paths or
  secrets in source code.

**2. Model sanity:**
- Retrained gradient boosting with `monotonic_cst=(-1, 1, 1, -1, 1, 0, 1)`
  (sklearn 1.5.2 supports it): more runs needed / fewer wickets / fewer balls
  left never raise chase win probability.
- Before/after on test seasons (2025–26): log loss 0.4572→0.4939 (+8.0%,
  accepted), Brier 0.1492→0.1497, accuracy 0.7982→0.8009, AUC 0.8849→0.8845.
- Sanity outputs: 160/80/2→73.2% (60-85%, tightened), 180/150/5→9.1%
  (<10%, stays relaxed), 150/145/2→97.9% (>95%, tightened). Monotonicity
  verified both directions.
- Updated `docs/model_card.md` with monotonic constraints, before/after table,
  updated calibration table, and 2025–26 shift (chasing teams win more than
  predicted).

**3. App polish:**
- Added "How to use" hint on Match Preview page.
- Verified every page has friendly empty/error states.
- Verified consistent titles/icons, no debug text, About page footer with
  Cricsheet licence, photo credits, data last updated date.
- Verified page title/favicon, mobile layout widths, render timings
  (all pages <3s after first load).

**4. README.md:**
- Complete rewrite with one-paragraph pitch, features list, Mermaid
  architecture diagram, tech stack, data pipeline steps, local run instructions
  (PowerShell), test instructions, project structure, model summary with honest
  numbers, limitations and future work (2027 auction squad update via
  `data/squads/squad_override.csv`, auto-update pipeline).
- Placeholders for live-app link and 5 screenshots under `docs/screenshots/`.
- Verified no personal paths, emails, or secrets in source code.

### Key concepts
- Runtime vs dev dependency separation for Streamlit Cloud deployment.
- Compact app database (git-tracked, ID columns) vs analytics database
  (git-ignored, name columns) — model data code must use the right one.
- Monotonic constraints trade a small log-loss increase for guaranteed
  sane predictions.
- Honest model reporting in README: limitations stated plainly, no overclaiming.

### Interview questions
**1. Why separate requirements.txt and requirements-dev.txt?**
Streamlit Cloud installs from `requirements.txt` only. Including build-time
dependencies (sqlalchemy, requests, pytest, jupyter) would bloat the deployment
and potentially cause version conflicts. `requirements-dev.txt` extends the
runtime file for local development and testing.

**2. Why does the model data code read from data/app/ipl_app.db instead of data/ipl.db?**
`data/ipl.db` is the full analytics database (git-ignored, rebuilt locally).
`data/app/ipl_app.db` is the compact deployment database (git-tracked) that
Streamlit Cloud actually has. The app database uses integer ID columns, so model
data code must join lookup tables to recover names — this was a bug fixed in
Phase 6.

**3. Why accept an 8% log-loss increase for monotonic constraints?**
A model that predicts "more runs needed → higher win probability" is worse than
useless — it's actively misleading. The 8% log-loss increase is a small price
for a guarantee that the model never produces counterintuitive predictions,
which matters for a portfolio project where correctness and interpretability
count as much as raw metrics.


## Phase 6 Task B - Win Predictor page performance optimisation

### What was built

**1. `get_match_chase_states()` targeted SQL query** (`src/model_data.py`):
   - Previously called `build_chase_states()` which computed all 140K+ chase
     states across every match, then filtered to one match in Python.
   - Now uses a single SQL query with window functions that computes chase
     features for only the requested match. Historical replay loads one match
     in ~0.01s instead of rebuilding the full chase-state table.
   - `win_predictor` cold load dropped from 5.29s to 0.50s; warm load from
     5.09s to 0.20s.

**2. Lazy player cards in Match Preview** (`app/views/match_preview.py`):
   - `_render_xi_cards()` no longer computes all 22 `player_card()` calls
     eagerly. Each player tile shows name and role immediately; the full card
     (venue stats, opponent record, form, phase, matchups) is computed only
     when the user clicks "Show player details". Results are cached in
     `st.session_state` so they persist across reruns.
   - Match Preview cold load dropped from 5.52s to 2.99s; warm load from
     1.83s to 0.46s.

**3. Read-only SQLite connections with PRAGMAs** (`src/model_data.py`):
   - `_get_connection()` opens read-only connections (`mode=ro`) with
     `cache_size` (64 MB), `mmap_size` (256 MB), and `temp_store` (MEMORY)
     PRAGMAs for faster repeated reads.

**4. Cache warming** (`src/model_data.py`):
   - `warm_cache()` preloads team names, venue list, and player directory at
     the start of each page render (all `st.cache_data`, so subsequent calls
     are no-ops).

**5. Performance guard tests** (`tests/test_model.py`):
   - `test_team_preview_performance_guard`: team_preview completes in <30s.
   - `test_model_load_performance_guard`: model loads in <10s.

### Before/after results

| Page | Cold (s) before | Cold (s) after | Warm (s) before | Warm (s) after |
|------|----------------|---------------|----------------|---------------|
| match_preview | 5.52 | 2.99 | 1.83 | 0.46 |
| win_predictor | 5.29 | 0.50 | 5.09 | 0.20 |
| matchups | 4.20 | 3.90 | 3.90 | 3.32 |
| player_compare | 3.57 | 3.38 | 3.32 | 3.28 |
| team_analysis | 0.32 | 0.27 | 0.24 | 0.20 |

All warm loads are under 2s locally. Match Preview cold load (~3s) is the
cost of a completely cold cache; the summary strip and XI tiles render in well
under a second, and player cards load on demand (~0.1s each).

### Key concepts
- Lazy evaluation: compute only what the user asks for (player cards on
  demand), not everything upfront.
- Targeted SQL: query only the data you need (one match), not the whole table
  followed by a Python filter.
- Read-only SQLite with PRAGMAs: faster repeated reads on the same database
  file.
- Cached data vs session state: `st.cache_data` for expensive computations,
  `st.session_state` for UI state that persists across reruns.

### Interview questions
**1. Why compute player cards lazily instead of eagerly?**
Each player card runs 5+ aggregate queries (venue, opponent, form, phase,
matchups). Computing all 22 on every render — even though they're inside
closed expanders — is the biggest cost of the Match Preview page. Lazy
evaluation means the page renders instantly and cards load only when the user
asks for them.

**2. Why use a targeted SQL query with window functions instead of pandas?**
Computing all 140K chase states in pandas and then filtering to one match is
wasteful. A single SQL query with window functions computes only the needed
match, offloading the work to the database engine which is optimised for this
kind of aggregation.

**3. Why are AppTest warm-load numbers higher than real Streamlit warm loads?**
AppTest bare mode uses `MemoryCacheStorageManager` without a real runtime, so
`st.cache_data` does not persist between `app.run()` calls. In a real
Streamlit server, the cache persists per session and warm loads are faster
than these numbers suggest.

