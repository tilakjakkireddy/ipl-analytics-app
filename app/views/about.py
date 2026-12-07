"""About / Methodology page: definitions, rules, credit, and data freshness."""

from __future__ import annotations

import streamlit as st

from app import components, data, theme
from app.sidebar import get_filters
from src import config


def render() -> None:
    get_filters()
    theme.page_header(
        "📘 About / Methodology",
        "How every number is calculated, where the data comes from, and what the app cannot know.",
    )

    freshness = data.data_freshness()
    theme.stat_grid(
        [
            {"label": "Matches", "value": components.int_fmt(freshness["matches"]), "sub": f"Seasons to {freshness['latest_season']}", "accent": "#2563EB"},
            {"label": "Deliveries", "value": components.int_fmt(freshness["deliveries"]), "sub": "Ball-by-ball rows", "accent": "#E23744"},
            {"label": "Coverage", "value": f"{freshness['first_match']} → {freshness['last_match']}", "sub": "First and last match date", "accent": "#16A34A"},
            {"label": "Data last updated", "value": str(freshness["database_modified"])[:10], "sub": "From the app database file", "accent": "#F59E0B"},
        ],
        columns=4,
    )

    st.markdown(
        """
### What this app is

An end-to-end IPL analytics project: Cricsheet ball-by-ball data is cleaned,
loaded into SQLite, summarised with SQL and pandas, and shown in Streamlit.
Every page is read-only. The UI never writes SQL; it calls `src.metrics` and
`src.preview`, which read `data/app/ipl_app.db`.

### Data credit

Ball-by-ball data comes from **[Cricsheet](https://cricsheet.org/downloads/)**,
used under the Cricsheet data licence. This is an independent learning project
and is not affiliated with the IPL, BCCI, or any franchise.

Player **full names and photos** come from **[Wikidata](https://www.wikidata.org/)**
(Cricinfo player ID property `P2697`), **[Wikipedia](https://en.wikipedia.org/)**
(article lead image), and **[Wikimedia Commons](https://commons.wikimedia.org/)**
(`P18` and strictly name-matched file search). Image licences vary; each photo links
to its Commons file page for the exact licence and author. Photos are loaded from
Wikimedia's thumbnail service, never scraped from ESPNcricinfo, the IPL, or Getty
Images. A player with no free image shows an initials avatar instead; optional local
photos can be added under `data/players/images/`. Manual corrections
can be added in `data/players/name_overrides.csv`.

### Metric definitions

| Metric | Definition |
| --- | --- |
| Matches | Distinct matches in which the player or team appears |
| Win % | Wins ÷ decided matches × 100; no-result matches are excluded |
| Strike rate | Runs ÷ balls faced × 100; wides are not balls faced |
| Batting average | Runs ÷ dismissals; run outs count as batter dismissals |
| Economy | Runs conceded ÷ legal balls × 6; byes and leg-byes are excluded |
| Bowling average | Runs conceded ÷ bowler wickets |
| Bowling strike rate | Legal balls ÷ bowler wickets |
| Dot ball % | Legal balls with zero runs off the bat ÷ legal balls |
| Boundary % | Boundary runs ÷ total runs × 100 |
| Powerplay / middle / death | Overs 1-6 / 7-15 / 16-20 |

### Reliability and advantage rules

Every context stat carries a sample size and a badge:

| Context | Reliable at |
| --- | --- |
| Batter at a venue | 60 balls |
| Batter versus an opponent | 60 balls |
| Batter versus a bowler | 12 balls |
| Bowler at a venue or versus an opponent | 24 legal balls |
| Recent form (last 5 matches) | 30 balls |
| Phase profile | 30 balls |

A **Limited** or **No data** sample is always neutral. It can never become an
advantage or disadvantage. A reliable stat becomes:

- **Advantage** when the context rate is at least
  `ADVANTAGE_RATE_DELTA_PCT` percent better than the player's career rate.
- **Disadvantage** when it is at least that far worse.
- **Neutral** when it is inside the threshold.

Matchup rules add dismissal thresholds: a batter dismissed three or more times
by the same bowler, or a bowler dismissing the same batter three or more times,
is a disadvantage/advantage. A batter strike rate at least
`ADVANTAGE_MATCHUP_SR_MULTIPLIER` times their career rate is an advantage.

### How the likely XI is picked

The XI is a **data-based estimate, not the official lineup**.

```text
pool    = players who appeared for the team in the latest two seasons
weight  = sum(season weight x matches) + 2.0 x last-five appearances
season weights: latest = {latest}, previous = {previous}
repair  = keep at least {batters} batting options and {bowlers} bowling options
```

The latest season is weighted higher so current form matters, but a player who
missed part of the newest season can still make the squad. A
`data/squads/squad_override.csv` file replaces the automatic pool for the teams
it lists, which is how auction knowledge can be injected without editing code.

### What the data cannot tell us

- There is no official selection, wicketkeeper, overseas, injury, or auction
  field. Roles come from batting and bowling volume only.
- Home versus away is a city match, not an official home-fixture list.
- Historic franchises have no current squad, so the preview shows a clear
  message rather than inventing players.
- The Win Predictor page is intentionally not built yet; that is Phase 5.

### Disclaimer

Based on historical data. For learning and analysis only, not betting advice.

Independent project. Not affiliated with or endorsed by the BCCI or the IPL.
""".format(
            latest=config.PREVIEW_SEASON_WEIGHTS.get(0, 1.0),
            previous=config.PREVIEW_SEASON_WEIGHTS.get(1, 0.6),
            batters=config.PREVIEW_MIN_BATTERS,
            bowlers=config.PREVIEW_MIN_BOWLING_OPTIONS,
        )
    )
