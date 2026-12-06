# IPL Metrics Definitions

> All metrics are implemented in `src/metrics.py` and read from the compact app
> database `data/app/ipl_app.db`. The notebook and Streamlit app should call
> these functions instead of re-writing SQL.

## 1. Data and match outcomes

- **Source:** Cricsheet men's IPL ball-by-ball data, current through
  **2026-05-31** (1,243 matches, 295,732 deliveries).
- **Normal result:** decided in regulation play (`result_type = 'normal'`).
- **Super-over result:** the match was tied and Cricsheet's `eliminator` field
  names the super-over winner (`result_type = 'tie_so'`). This winner counts as
  a normal win/loss for win-percentage calculations.
- **No result:** abandoned or otherwise undecided (`result_type = 'no_result'`).
  No-result matches are **excluded from win-percentage denominators**.
- **Super overs in player stats:** super-over deliveries are included in career
  totals and fall into the powerplay phase (overs 1-6).

## 2. Batting metrics

| Metric | Formula | Notes |
| --- | --- | --- |
| Runs | `SUM(runs_off_bat)` | Runs scored off the bat only |
| Balls faced | Count of deliveries where `is_wide = 0` | No-balls **do** count as a ball faced |
| Dismissals | Count of wickets where the batter is the dismissed player | Retired hurt is not a dismissal |
| Strike rate | `runs / balls_faced * 100` | Runs per 100 balls |
| Batting average | `runs / dismissals` | Runs per dismissal; `NULL` with 0 dismissals |
| Boundary % | `boundary_runs / runs * 100` | Share of runs scored in fours and sixes |
| Boundary ball % | `boundaries / balls_faced * 100` | Share of balls hit for four or six |
| Dot-ball % | `dot_balls / balls_faced * 100` | Dot ball = no run off the bat on a non-wide |

## 3. Bowling metrics

| Metric | Formula | Notes |
| --- | --- | --- |
| Legal balls | Count of deliveries where `is_legal_ball = 1` | Excludes wides and no-balls |
| Runs conceded | `SUM(bowler_runs)` | Excludes byes and leg-byes |
| Wickets | Wickets excluding run out, retired hurt, retired out, obstructing the field | Only bowler-credited dismissals |
| Economy | `runs_conceded / legal_balls * 6` | Runs per over |
| Bowling average | `runs_conceded / wickets` | Runs per wicket |
| Bowling strike rate | `legal_balls / wickets` | Balls per wicket |
| Dot-ball % | `dot_balls / legal_balls * 100` | Legal ball with zero runs charged to the bowler |

## 4. Phases

| Phase | Overs |
| --- | --- |
| Powerplay | 1-6 |
| Middle | 7-15 |
| Death | 16-20 |

`phase_stats(player, role)` returns one row per phase so the three rows always
add up to the player's overall batting or bowling totals.

## 5. Team and match metrics

| Metric | Formula | Notes |
| --- | --- | --- |
| Scheduled matches | All matches a team appeared in | Includes no-results |
| Decided matches | Scheduled matches where `result_type <> 'no_result'` | Win-% denominator |
| Wins | Matches where the team is `winner` | Includes super-over wins |
| Losses | Decided matches minus wins | |
| Win % | `wins / decided_matches * 100` | No-results excluded |
| Toss impact | `toss_winner_wins / decided_matches * 100` | Split by `bat` / `field` |
| Chase win % | Second-innings wins / decided chases | By venue |

## 6. Function catalog

| Function | Returns | Purpose |
| --- | --- | --- |
| `team_summary(season=None, min_matches=0, season_start=None, season_end=None)` | DataFrame | Win/loss record per franchise |
| `toss_impact(season=None, season_start=None, season_end=None)` | DataFrame | Toss winner win % by decision |
| `home_away_summary(team, season_start=None, season_end=None)` | DataFrame | Home versus away/neutral win % |
| `venue_summary(venue=None, min_matches=0)` | DataFrame | First/second innings averages and chase % |
| `venue_toss_impact(venue)` | DataFrame | Toss winner win % at one venue |
| `batter_summary(filters=None, min_balls=0)` | DataFrame | Batting totals and rates |
| `bowler_summary(filters=None, min_balls=0)` | DataFrame | Bowling totals and rates |
| `player_season_summary(player)` | DataFrame | Batting and bowling totals by season |
| `phase_stats(player, role='batter', season_start=None, season_end=None)` | DataFrame | Powerplay/middle/death split |
| `team_phase_stats(team, season_start=None, season_end=None)` | DataFrame | Team batting and bowling by phase |
| `player_compare(p1, p2)` | DataFrame | Two-player batting/bowling comparison |
| `batter_vs_bowler(batter, bowler)` | DataFrame | Head-to-head matchup |
| `hyderabad_summary()` | DataFrame | Rajiv Gandhi Stadium and SRH home numbers |
| `season_trend(team=None)` | DataFrame | Scoring rate and boundaries by season |
| `top_n(metric, n=10, role='batter', min_balls=0, season=None)` | DataFrame | Threshold-filtered leaderboard |
| `seasons()`, `teams()`, `venues()`, `player_directory()` | DataFrame | Filter options for the app |
| `data_freshness()` | dict | Match coverage and database file timestamp |

### Supported filters

`batter_summary` accepts `batter`, `team`, `season`, `season_start`,
`season_end`, and `venue`.
`bowler_summary` accepts `bowler`, `team`, `season`, `season_start`,
`season_end`, and `venue`.
Unknown filter keys raise a `ValueError` instead of being silently ignored.

### Threshold guidance

- Batting rankings: `min_balls=300` for a single season, `min_balls=1000` for
  career leaderboards.
- Bowling rankings: `min_balls=300` for a single season, `min_balls=600` for
  career leaderboards (100 overs).
- Team rankings: `min_matches=10` to remove small samples.
- Venue rankings: `min_matches=10`.

## 7. Safe arithmetic

All rate metrics use `safe_divide`, which returns `None` instead of raising or
producing infinity when the denominator is zero. In SQL the same protection is
applied with `NULLIF(denominator, 0)`.

## 8. Known caveats

- Cricsheet does not record a super-over winner for a tied match without an
  `eliminator` row. The current archive has an eliminator for all 16 ties, and
  `docs/sql_results.md` verifies this.
- Batting average treats a batter who is not dismissed as having no average
  (`NULL`), not zero.
- The 2026 season is partial (data ends 2026-05-31), so season totals for 2026
  are lower than a full season.

## 9. Player display names and photos

`player_profiles` is a build-time table keyed by the Cricsheet short name. The
short name remains the join key for every delivery and aggregate; `display_name`
is used only for display. Full names and photos come from Wikidata (`P2697`
Cricinfo player ID, English label, `P18` image) and Wikimedia Commons
(`imageinfo` thumbnail, file page, licence). When a full name is missing the
short name is shown; when a photo is missing the app shows an initials avatar.
Manual corrections in `data/players/name_overrides.csv` win over automatic data.

## 10. "All stadiums" scope

`All stadiums` is a UI sentinel, not a venue. In that mode the app reports the
overall head-to-head, recent form, likely XIs, player cards, and a
stadium-by-stadium table (`team_venue_breakdown`). Venue-only rules such as
"strike rate at this ground" are skipped and shown as neutral "venue not
selected". No venue average, chase rate, or toss trend is invented for the
all-stadiums scope. `team_venue_breakdown` uses decided matches for win % and
tags a stadium split `Reliable` only at 5+ decided matches.

## 11. Match Preview: venue-specific vs overall numbers

| Number | Scope | UI label |
| --- | --- | --- |
| Head-to-head at the selected stadium | Venue-specific | "Head-to-head at <venue>" |
| Overall head-to-head | Overall | "Overall head-to-head Â· All venues" |
| Average first/second-innings score | Venue-specific | "At this venue" |
| Chase win % and chase count | Venue-specific | "At this venue" |
| Toss decision and toss-winner win % | Venue-specific | "Toss winner wins Â· <N> decided matches" |
| Stadium-by-stadium team record (All stadiums) | Per stadium | "Stadium-by-stadium record" |
| Recent form (last 5) | Overall | "Overall Â· last 5 matches across all venues" |
| Likely XI and squad pool | Overall | "all venues" in the section subtitle |
| Player batting/bowling at the venue | Venue-specific | "Strike rate at <venue>", "Economy at <venue>" |
| Player career, vs opponent, recent form, phase | Overall | "career, all venues", "last 5 matches overall" |
| Key batter-vs-bowler matchups | Overall | "Career batter-vs-bowler record across all venues" |

When "All stadiums" is selected, venue-only numbers are not calculated and are
shown as "not selected". The overall head-to-head and the stadium breakdown are
still real data.

### Head-to-head counting rule

A super-over result (`tie_so`) counts as a **win** for the side that won the
super over, because the super over decides the match. `ties` counts only matches
with no winner at all, and a separate `super_over` count is shown so the tie is
still visible. Therefore `wins_team1 + wins_team2 + ties + no_results = matches`.
Win % uses matches with a winner; ties and no-result games are excluded.
