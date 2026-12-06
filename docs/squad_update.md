# Updating Squads After the Auction

> The preview engine reads `data/squads/squad_override.csv` when it exists.
> This is how you refresh teams and players after the 2027 auction without
> editing Python code.

## 1. Where the file goes

```text
data/
  squads/
    squad_override.csv
```

Create the `data/squads/` folder if it does not exist. The file is read every
time `src.preview.likely_xi()` runs, so no database rebuild is needed. Commit
the CSV to git so Streamlit Cloud sees it after deployment.

## 2. Required columns

The file must have exactly these two column names:

| Column | Meaning | Example |
| --- | --- | --- |
| `team` | Canonical franchise name | `Royal Challengers Bengaluru` |
| `player` | Player name as used by Cricsheet | `V Kohli` |

One row per player:

```csv
team,player
Royal Challengers Bengaluru,V Kohli
Royal Challengers Bengaluru,RM Patidar
Royal Challengers Bengaluru,KH Pandya
Sunrisers Hyderabad,TM Head
Sunrisers Hyderabad,PJ Cummins
```

Extra columns are ignored. Missing `team` or `player` raises a clear message
instead of silently using the wrong squad.

## 3. How the override is used

- If the file exists **and** contains rows for a team, those players become
  that team's squad pool.
- If the file does not exist, or has no rows for a team, the engine falls back
  to the automatic pool: everyone who batted or bowled for the team in the
  latest two seasons.
- The XI is still picked by data: weighted matches (latest season counts more),
  extra weight for the team's last five matches, then the balance repair (at
  least six batting options and five bowling options).

## 4. New franchises with no history

A new team has no rows in `matches`, so the automatic pool is empty. Add the
new team to the CSV:

```csv
team,player
New Franchise 2027,Player One
New Franchise 2027,Player Two
```

`likely_xi("New Franchise 2027")` then returns those players instead of an
error. Their stats show `No data` until they play, and the card message says
the sample is unavailable. `team_preview()` still needs at least one team with
history; it returns a clear message for an unknown team rather than raising.

## 5. Name rules

- **Team names must be canonical.** Use the names in `teams` (for example
  `Delhi Capitals`, not `Delhi Daredevils`).
- **Player names must match Cricsheet.** Use the same spelling as the
  `players` table. An unknown player is kept in the pool with `No data` stats
  so you can still see the name, but no numbers are invented.
- Duplicate player rows for the same team are removed automatically.

## 6. What the data cannot tell us

The dataset has no wicketkeeper or overseas status field, so the preview never
labels a player as a wicketkeeper or an overseas signing. Roles come from
batting and bowling volume only: batter, bowler, or all-rounder.

## 7. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `Squad override must have columns team and player` | Header typo | Rename the columns exactly |
| Team still shows the auto squad | Team name is not canonical or not in the CSV | Match the `teams` table spelling |
| Player card shows `No data` | Player name does not match Cricsheet | Check the spelling in the `players` table |
| New team returns a message | No override rows for that team | Add rows to the CSV |
