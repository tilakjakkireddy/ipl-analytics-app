# Advantage and Disadvantage Rules

> Every advantage and disadvantage in a player card is produced by a fixed
> rule in `src/preview.py`. Thresholds live in `src/config.py`. No rule uses a
> guess or a hand-entered number.

## 1. Reliability tags

Each stat carries a sample size and one of three tags:

| Tag | Meaning |
| --- | --- |
| `Reliable` | Sample is at or above the rule's minimum |
| `Limited` | Some data, but below the minimum |
| `No data` | Zero balls or innings |

Minimum samples:

| Context | Minimum sample | Config constant |
| --- | --- | --- |
| Batter at a venue | 60 balls faced | `RELIABILITY_BATTER_VENUE_BALLS` |
| Batter vs an opponent | 60 balls faced | `RELIABILITY_BATTER_TEAM_BALLS` |
| Batter vs a bowler | 12 balls | `RELIABILITY_BATTER_BOWLER_BALLS` |
| Bowler at a venue / vs an opponent | 24 legal balls | `RELIABILITY_BOWLER_BALLS` |
| Recent form (last 5 matches) | 30 balls | `RELIABILITY_FORM_BALLS` |
| Phase profile | 30 balls | `RELIABILITY_PHASE_BALLS` |

**Rule:** a `Limited` or `No data` sample is always shown as neutral. It can
never create an advantage or a disadvantage.

## 2. Batting rules

| Rule ID | Condition for advantage | Condition for disadvantage |
| --- | --- | --- |
| `batting_strike_rate_at_venue` | Venue strike rate is at least 10% above career strike rate, with 60+ balls | At least 10% below career strike rate, with 60+ balls |
| `batting_strike_rate_vs_team` | Strike rate vs the opponent is at least 10% above career, with 60+ balls | At least 10% below career, with 60+ balls |
| `batting_strike_rate_in_form` | Last-5-match strike rate is at least 10% above career, with 30+ balls | At least 10% below career, with 30+ balls |
| `batter_dominates_bowler` | Strike rate vs a specific bowler is at least 1.25x career, with 12+ balls | - |
| `batter_dismissed_by_bowler` | - | Dismissed 3+ times by the same bowler, with 12+ balls |

The percentage threshold is `ADVANTAGE_RATE_DELTA_PCT = 10.0`.
The dominance multiplier is `ADVANTAGE_MATCHUP_SR_MULTIPLIER = 1.25`.
The dismissal threshold is `ADVANTAGE_DOMINANCE_DISMISSALS = 3`.

## 3. Bowling rules

| Rule ID | Condition for advantage | Condition for disadvantage |
| --- | --- | --- |
| `bowling_economy_at_venue` | Venue economy is at least 10% better (lower) than career, with 24+ legal balls | At least 10% worse, with 24+ legal balls |
| `bowling_economy_vs_team` | Economy vs the opponent is at least 10% better than career, with 24+ legal balls | At least 10% worse, with 24+ legal balls |
| `bowling_best_phase` | Best reliable phase economy is at least 10% better than career | - |
| `bowler_dismisses_batter` | Dismissed a specific opponent batter 3+ times, with 12+ balls | - |
| `bowler_economical_vs_batter` | Economy vs a specific batter is at least 10% better than career, with 12+ balls | - |

Lower economy is better, so the comparison direction is reversed for bowling.

## 4. Matchup rules

`player_card()` receives the opposition XI. It looks up every batter-bowler
pair that involves the player and an opponent:

- **Batter:** compares strike rate and dismissals against each opposition
  bowler who has bowled to them.
- **Bowler:** compares economy and dismissals against each opposition batter
  they have faced.

A pair with 1-11 balls is listed as neutral with its exact sample size. A pair
with zero balls is not shown, because there is nothing to report.

## 5. Role classification

Roles use career volume only:

| Role | Condition |
| --- | --- |
| `all-rounder` | 300+ balls faced and 300+ legal balls, with the smaller volume at least 40% of the larger |
| `batter` | 200+ balls faced and average batting position 1-6, when batting volume is the larger skill |
| `bowler` | 200+ legal balls and more bowling than batting volume, or 200+ legal balls as the fallback |
| `unknown` | Not enough data for any of the above |

The 40% ratio (`ROLE_ALL_ROUNDER_RATIO`) stops a specialist batter who bowled
occasionally from being labelled an all-rounder. For example, a player with
5,000 balls faced and 300 legal balls is a batter, not an all-rounder.

There is no wicketkeeper or overseas field in the data, so those labels are
never used.

## 6. XI balance rules

The automatic squad pool is everyone who appeared for the team in the latest
two seasons. The latest season is weighted higher so current form matters while
a player who missed part of the newest season can still be selected:

```text
pool   = players with a season row in season N or season N-1
weight = 1.0 x latest-season matches + 0.6 x previous-season matches
         + 2.0 x appearances in the team's last 5 matches
```

The season weights live in `src/config.py` as
`PREVIEW_SEASON_WEIGHTS = {0: 1.0, 1: 0.6}`; index 0 is the latest season.

The XI starts as the top 11 players by weight. It is then repaired until it
has:

- at least **6 batting options** (`PREVIEW_MIN_BATTERS`), and
- at least **5 bowling options** (`PREVIEW_MIN_BOWLING_OPTIONS`).

A batting option is a batter or all-rounder, or a player with 60+ balls faced
in the pool window. A bowling option is a bowler or all-rounder, or a player
with 60+ legal balls in the pool window. A `data/squads/squad_override.csv`
file replaces the automatic pool for the teams it lists.

## 7. Why this is honest

- The same rule always produces the same label for the same numbers.
- Every reason string includes the observed value, the baseline value, and the
  sample size.
- Small samples are visible as neutral instead of being hidden or inflated.
- No rule uses reputation, auction price, or manual judgement.

## 8. All-stadiums mode

When no single venue is selected, venue-based advantage and disadvantage rules
are not evaluated. The player card keeps the reliable career, opponent, recent
form, phase, and matchup rules, and adds a neutral `venue_not_selected` item.
A neutral item can never become an advantage or disadvantage. This avoids
comparing a player with a mixed set of grounds as if it were one venue.
