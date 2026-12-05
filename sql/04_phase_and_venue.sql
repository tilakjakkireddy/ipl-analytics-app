-- ===========================================================================
-- 04_phase_and_venue.sql
-- Match phases (powerplay/middle/death), venue scoring, and chase rates.
-- Run with: python -m src.run_queries
-- ===========================================================================

-- @query phase_run_rates
-- @title Run rate by match phase
-- @question How does scoring speed change across powerplay, middle, and death overs?
-- Technique: CTE + window function for each phase's share of total runs.
WITH phases AS (
    SELECT
        CASE
            WHEN over_number <= 6  THEN 'powerplay (1-6)'
            WHEN over_number <= 15 THEN 'middle (7-15)'
            ELSE 'death (16-20)'
        END                    AS phase,
        SUM(total_runs)        AS runs,
        SUM(is_legal_ball)     AS legal_balls,
        COUNT(*)               AS deliveries
    FROM deliveries
    WHERE innings <= 2
    GROUP BY phase
)
SELECT
    phase,
    deliveries,
    runs,
    legal_balls,
    ROUND(runs * 6.0 / legal_balls, 2)     AS run_rate,
    ROUND(100.0 * runs / SUM(runs) OVER (), 2) AS share_of_runs_pct
FROM phases
ORDER BY CASE phase
    WHEN 'powerplay (1-6)' THEN 1
    WHEN 'middle (7-15)'   THEN 2
    ELSE 3
END;


-- @query phase_boundary_rates
-- @title Boundary rate by match phase
-- @question In which phase do batters hit boundaries most often?
-- Technique: CTE + conditional aggregation.
WITH phases AS (
    SELECT
        CASE
            WHEN over_number <= 6  THEN 'powerplay (1-6)'
            WHEN over_number <= 15 THEN 'middle (7-15)'
            ELSE 'death (16-20)'
        END                                           AS phase,
        SUM(is_boundary)                              AS boundaries,
        SUM(CASE WHEN is_wide = 0 THEN 1 ELSE 0 END)  AS balls_faced,
        SUM(runs_off_bat)                             AS runs_off_bat
    FROM deliveries
    WHERE innings <= 2
    GROUP BY phase
)
SELECT
    phase,
    boundaries,
    balls_faced,
    runs_off_bat,
    ROUND(100.0 * boundaries / balls_faced, 2) AS boundary_pct
FROM phases
ORDER BY CASE phase
    WHEN 'powerplay (1-6)' THEN 1
    WHEN 'middle (7-15)'   THEN 2
    ELSE 3
END;


-- @query venue_first_innings_scores
-- @title Average first-innings score by venue
-- @question Which grounds produce the highest first-innings totals?
-- Technique: CTE that builds one row per match innings.
WITH innings_totals AS (
    SELECT
        d.match_id,
        m.venue,
        SUM(d.total_runs) AS score
    FROM deliveries d
    JOIN matches m ON m.match_id = d.match_id
    WHERE d.innings = 1
    GROUP BY d.match_id, m.venue
)
SELECT
    venue,
    COUNT(*)              AS matches,
    ROUND(AVG(score), 1)  AS avg_first_innings,
    MIN(score)            AS lowest_score,
    MAX(score)            AS highest_score
FROM innings_totals
GROUP BY venue
HAVING COUNT(*) >= 10
ORDER BY avg_first_innings DESC;


-- @query venue_chase_win_pct
-- @title Chase win percentage by venue
-- @question At which grounds is defending a total easiest?
-- Technique: CTE that links each second innings to the match winner.
WITH chases AS (
    SELECT
        d.match_id,
        m.venue,
        d.batting_team AS chasing_team,
        m.winner
    FROM deliveries d
    JOIN matches m ON m.match_id = d.match_id
    WHERE d.innings = 2
      AND m.result_type <> 'no_result'
    GROUP BY d.match_id, m.venue, d.batting_team, m.winner
)
SELECT
    venue,
    COUNT(*)                                                   AS chases,
    SUM(CASE WHEN winner = chasing_team THEN 1 ELSE 0 END)     AS chase_wins,
    ROUND(
        100.0 * SUM(CASE WHEN winner = chasing_team THEN 1 ELSE 0 END) / COUNT(*),
        2
    )                                                          AS chase_win_pct
FROM chases
GROUP BY venue
HAVING COUNT(*) >= 10
ORDER BY chase_win_pct DESC;


-- @query highest_team_totals
-- @title Highest team innings totals
-- @question What are the highest single-innings scores in IPL history?
-- Technique: CTE + RANK() window function.
WITH innings_totals AS (
    SELECT
        d.match_id,
        d.innings,
        d.batting_team,
        m.venue,
        SUM(d.total_runs) AS score,
        SUM(d.is_wicket)  AS wickets
    FROM deliveries d
    JOIN matches m ON m.match_id = d.match_id
    WHERE d.innings <= 2
    GROUP BY d.match_id, d.innings, d.batting_team, m.venue
)
SELECT
    match_id,
    innings,
    batting_team,
    venue,
    score,
    wickets,
    RANK() OVER (ORDER BY score DESC) AS score_rank
FROM innings_totals
ORDER BY score DESC
LIMIT 20;
