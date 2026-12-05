-- ===========================================================================
-- 05_head_to_head_and_hyderabad.sql
-- Head-to-head records, Hyderabad venue analysis, and running season totals.
-- Run with: python -m src.run_queries
-- ===========================================================================

-- @query head_to_head
-- @title All-time head-to-head records
-- @question Which franchise dominates each head-to-head rivalry?
-- Technique: CTE that orders each team pair alphabetically.
WITH pairs AS (
    SELECT
        match_id,
        winner,
        CASE WHEN team1 < team2 THEN team1 ELSE team2 END AS team_a,
        CASE WHEN team1 < team2 THEN team2 ELSE team1 END AS team_b
    FROM matches
    WHERE result_type <> 'no_result'
)
SELECT
    team_a,
    team_b,
    COUNT(*)                                             AS matches,
    SUM(CASE WHEN winner = team_a THEN 1 ELSE 0 END)     AS team_a_wins,
    SUM(CASE WHEN winner = team_b THEN 1 ELSE 0 END)     AS team_b_wins,
    ROUND(
        100.0 * SUM(CASE WHEN winner = team_a THEN 1 ELSE 0 END) / COUNT(*), 2
    )                                                    AS team_a_win_pct
FROM pairs
GROUP BY team_a, team_b
HAVING COUNT(*) >= 10
ORDER BY matches DESC
LIMIT 20;


-- @query head_to_head_recent
-- @title Recent head-to-head records (2021 onwards)
-- @question Which recent rivalries are the most one-sided?
-- Technique: CTE + season filter.
WITH recent AS (
    SELECT
        winner,
        CASE WHEN team1 < team2 THEN team1 ELSE team2 END AS team_a,
        CASE WHEN team1 < team2 THEN team2 ELSE team1 END AS team_b
    FROM matches
    WHERE result_type <> 'no_result'
      AND season_year >= 2021
)
SELECT
    team_a,
    team_b,
    COUNT(*)                                         AS matches,
    SUM(CASE WHEN winner = team_a THEN 1 ELSE 0 END) AS team_a_wins,
    SUM(CASE WHEN winner = team_b THEN 1 ELSE 0 END) AS team_b_wins
FROM recent
GROUP BY team_a, team_b
HAVING COUNT(*) >= 5
ORDER BY matches DESC
LIMIT 15;


-- @query hyderabad_venue_summary
-- @title Scoring at the Rajiv Gandhi International Stadium
-- @question How many runs are scored in each innings at the Hyderabad ground?
-- Technique: CTE that aggregates each match innings.
WITH innings_totals AS (
    SELECT
        d.match_id,
        d.innings,
        SUM(d.total_runs) AS score
    FROM deliveries d
    JOIN matches m ON m.match_id = d.match_id
    WHERE m.venue = 'Rajiv Gandhi International Stadium'
      AND d.innings <= 2
    GROUP BY d.match_id, d.innings
)
SELECT
    innings,
    COUNT(*)             AS innings_count,
    ROUND(AVG(score), 1) AS avg_score,
    MIN(score)           AS lowest_score,
    MAX(score)           AS highest_score
FROM innings_totals
GROUP BY innings
ORDER BY innings;


-- @query hyderabad_team_record
-- @title Sunrisers Hyderabad home record at Hyderabad
-- @question How does SRH perform against each opponent at their home ground?
-- Technique: CTE + conditional aggregation.
WITH home_matches AS (
    SELECT
        match_id,
        CASE
            WHEN team1 = 'Sunrisers Hyderabad' THEN team2
            ELSE team1
        END AS opponent,
        CASE WHEN winner = 'Sunrisers Hyderabad' THEN 1 ELSE 0 END AS srh_win
    FROM matches
    WHERE venue = 'Rajiv Gandhi International Stadium'
      AND (team1 = 'Sunrisers Hyderabad' OR team2 = 'Sunrisers Hyderabad')
      AND result_type <> 'no_result'
)
SELECT
    opponent,
    COUNT(*)                  AS matches,
    SUM(srh_win)              AS srh_wins,
    COUNT(*) - SUM(srh_win)   AS srh_losses,
    ROUND(100.0 * SUM(srh_win) / COUNT(*), 2) AS srh_win_pct
FROM home_matches
GROUP BY opponent
ORDER BY matches DESC;


-- @query running_season_runs
-- @title Cumulative runs by season
-- @question How has total IPL scoring grown, and what is the three-season trend?
-- Technique: CTE + SUM() OVER running total + moving average window.
WITH season_runs AS (
    SELECT
        m.season_year,
        SUM(d.total_runs) AS runs,
        COUNT(DISTINCT d.match_id) AS matches
    FROM deliveries d
    JOIN matches m ON m.match_id = d.match_id
    GROUP BY m.season_year
)
SELECT
    season_year,
    matches,
    runs,
    SUM(runs) OVER (ORDER BY season_year) AS cumulative_runs,
    ROUND(
        AVG(runs) OVER (
            ORDER BY season_year
            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
        ),
        0
    ) AS three_season_avg
FROM season_runs
ORDER BY season_year;
