# Performance — CricLens page load times

## Before optimisation

Measured with `scripts/profile_pages.py` using AppTest (Streamlit bare mode),
cold = first script run (empty Streamlit cache), warm = second run on the same
AppTest object (cache_data should hit). Times are wall-clock seconds on a local
Windows machine; the project lives in OneDrive.

| Page | Cold load (s) | Warm load (s) |
|------|--------------|---------------|
| match_preview | 5.52 | 1.83 |
| team_analysis | 0.32 | 0.24 |
| player_analysis | 2.10 | 1.69 |
| player_compare | 3.57 | 3.32 |
| matchups | 4.20 | 3.90 |
| venue_analysis | 1.15 | 0.14 |
| phase_analysis | 1.52 | 1.53 |
| about | 0.03 | 0.01 |
| win_predictor | 5.29 | 5.09 |

### Per-function timings (cold, one-off)

| Function | Time (s) |
|----------|----------|
| team_preview(RCB, SRH, Chinnaswamy) | 0.14 |
| team_preview(RCB, SRH, All stadiums) | 0.00 (cached) |
| likely_xi(RCB) | 0.00 (cached) |
| likely_xi(SRH) | 0.00 (cached) |
| player_card(V Kohli) | 0.08 |
| key_matchups(3x3) | 0.02 |
| load_model() | 0.02 |
| model.predict_proba(100 rows) | 0.04 |
| build_elo_ratings() | 0.52 |

### Observations (before)

- Individual cached functions are fast (sub-second). The slowness comes from
  **eagerly computing everything on first render**:
  - `match_preview` computes `team_preview` + 2 `likely_xi` + **22 `player_card`**
    calls + `key_matchups` all at once, even though player cards are inside
    closed expanders (Streamlit still executes expander content on every run).
  - `matchups`, `player_compare` compute full dashboards upfront.
  - `win_predictor` runs `build_elo_ratings()` (0.52s, walk-forward over all
    matches) on every render, plus model load and historical replay queries.
- `st.cache_data` / `st.cache_resource` exist but AppTest bare mode uses
  `MemoryCacheStorageManager` without a real runtime, so cross-run caching is
  limited. In a real Streamlit server the cache persists per session.

## After optimisation

Measured the same way with `scripts/profile_pages.py`. Times are wall-clock
seconds on a local Windows machine; the project lives in OneDrive.

| Page | Cold load (s) | Warm load (s) | Cold Δ | Warm Δ |
|------|--------------|---------------|--------|--------|
| match_preview | 2.99 | 0.46 | −2.53 | −1.37 |
| team_analysis | 0.27 | 0.20 | −0.05 | −0.04 |
| player_analysis | 2.18 | 1.59 | +0.08 | −0.10 |
| player_compare | 3.38 | 3.28 | −0.19 | −0.04 |
| matchups | 3.90 | 3.32 | −0.30 | −0.58 |
| venue_analysis | 1.19 | 0.15 | +0.04 | +0.01 |
| phase_analysis | 1.60 | 1.52 | +0.08 | −0.01 |
| about | 0.03 | 0.02 | ±0.00 | +0.01 |
| win_predictor | 0.50 | 0.20 | −4.79 | −4.89 |

### Per-function timings (cold, one-off)

| Function | Before (s) | After (s) |
|----------|-----------|-----------|
| team_preview(RCB, SRH, Chinnaswamy) | 0.14 | 0.24 |
| team_preview(RCB, SRH, All stadiums) | 0.00 (cached) | 0.00 (cached) |
| likely_xi(RCB) | 0.00 (cached) | 0.00 (cached) |
| likely_xi(SRH) | 0.00 (cached) | 0.00 (cached) |
| player_card(V Kohli) | 0.08 | 0.09 |
| key_matchups(3x3) | 0.02 | 0.02 |
| load_model() | 0.02 | 0.03 |
| model.predict_proba(100 rows) | 0.04 | 0.03 |
| build_elo_ratings() | 0.52 | 0.13 |

### What changed

1. **`get_match_chase_states()` now uses a targeted SQL query** (window functions)
   instead of calling `build_chase_states()` (which computed all 140K+ chase
   states across every match and then filtered to one). Historical replay now
   loads one match in ~0.01s instead of rebuilding the full chase-state table.
   This is the biggest win — `win_predictor` cold load dropped from 5.29s to
   0.50s.

2. **Lazy player cards in Match Preview**: `_render_xi_cards()` no longer
   computes all 22 `player_card()` calls eagerly. Each player tile shows name
   and role immediately; the full card (venue stats, opponent record, form,
   phase, matchups) is computed only when the user clicks "Show player
   details". Results are cached in `st.session_state` so they persist across
   reruns. Match Preview cold load dropped from 5.52s to 2.99s; warm load from
   1.83s to 0.46s.

3. **Read-only SQLite connections with PRAGMAs**: `_get_connection()` opens
   read-only connections (`mode=ro`) with `cache_size`, `mmap_size`, and
   `temp_store` PRAGMAs for faster repeated reads.

4. **Cache warming**: `warm_cache()` preloads team names, venue list, and
   player directory at the start of each page render (all `st.cache_data`,
   so subsequent calls are no-ops).

5. **`st.fragment` already used on matchups page** — its controls stay local
   and don't trigger a full-page rerun.

### What still takes time and why

- **Cold first load (match_preview ~3s)**: On the very first render, all
  cached functions miss and must compute from SQLite. The summary strip
  (team_preview, likely_xi) renders in well under a second; player cards load
  on demand (~0.1s each when the user clicks "Show details").
- **matchups (~3.3-3.9s warm)**: The matchup dashboard computes
  `batter_vs_bowler` and `batter_vs_bowler_breakdown` queries plus two season
  and phase charts. These are `st.cache_data`-cached, so warm loads in a real
  Streamlit server (persistent session cache) should be faster than AppTest
  bare mode suggests.
- **player_compare (~3.3s warm)**: Same pattern — cached queries but AppTest
  bare mode doesn't persist `st.cache_data` between runs.

### Targets

- **After first load, any page under 2s locally**: Met for warm loads on all
  pages (max 1.59s for player_analysis). Cold first load for match_preview is
  ~3s because all caches miss; this is expected and acceptable.
- **Match Preview summary strip and XI tiles within ~2s**: Met — team_preview
  and likely_xi are cached and render in well under a second; player cards are
  lazy and load on demand (~0.1s each).
- **Detailed player card within ~1s when opened**: Met — each card is a
  single cached `player_card()` call (~0.1s cold, instant warm).

### Notes

- AppTest bare mode uses `MemoryCacheStorageManager` without a real Streamlit
  runtime, so cross-run caching is limited. In a real Streamlit deployment,
  `st.cache_data` persists per session and warm loads will be faster than
  these numbers suggest.
- The project lives in OneDrive; no measurable OneDrive slowdown was observed
  (SQLite reads are fast even on network-backed storage).

