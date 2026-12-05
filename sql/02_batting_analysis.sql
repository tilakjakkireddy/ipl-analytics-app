-- ===========================================================================
-- 02_batting_analysis.sql
-- Batting leaderboards: runs, season ranks, strike rate, and boundaries.
-- Run with: python -m src.run_queries
-- ===========================================================================

-- @query top_run_scorers
-- @title All-time top run scorers
-- @question Who are the highest run scorers in IPL history?
SELECT
    batter,
    COUNT(DISTINCT match_id)                                  AS matches,
    SUM(runs_off_bat)                                         AS runs,
    SUM(CASE WHEN is_wide = 0 THEN 1 ELSE 0 END)              AS balls_faced,
    ROUND(100.0 * SUM(runs_off_bat)
          / SUM(CASE WHEN is_wide = 0 THEN 1 ELSE 0 END), 2)  AS strike_rate
FROM deliveries
GROUP BY batter
ORDER BY runs DESC
LIMIT 15;


-- @query top_run_scorers_by_season
-- @title Top five run scorers in each season
-- @question Who were the leading run scorers in every IPL season?
-- Technique: CTE + RANK() partitioned by season.
WITH batter_season AS (
    SELECT
        m.season_year,
        d.batter,
        SUM(d.runs_off_bat)                              AS runs,
        SUM(CASE WHEN d.is_wide = 0 THEN 1 ELSE 0 END)   AS balls_faced
    FROM deliveries d
    JOIN matches m ON m.match_id = d.match_id
    GROUP BY m.season_year, d.batter
),
ranked AS (
    SELECT
        season_year,
        batter,
        runs,
        balls_faced,
        RANK() OVER (PARTITION BY season_year ORDER BY runs DESC) AS season_rank
    FROM batter_season
)
SELECT season_year, season_rank, batter, runs, balls_faced
FROM ranked
WHERE season_rank <= 5
ORDER BY season_year, season_rank;


-- @query batter_strike_rate
-- @title Best career strike rates (minimum 1,000 runs)
-- @question Which batters score fastest among players with at least 1,000 runs?
-- Technique: CTE + HAVING filter on aggregated runs.
WITH career AS (
    SELECT
        batter,
        SUM(runs_off_bat)                              AS runs,
        SUM(CASE WHEN is_wide = 0 THEN 1 ELSE 0 END)   AS balls_faced
    FROM deliveries
    GROUP BY batter
)
SELECT
    batter,
    runs,
    balls_faced,
    ROUND(100.0 * runs / balls_faced, 2) AS strike_rate
FROM career
WHERE runs >= 1000
ORDER BY strike_rate DESC
LIMIT 20;


-- @query boundary_percentage
-- @title Boundary dependence of top run scorers
-- @question What share of each batter's runs comes from fours and sixes?
-- Technique: CTE + conditional aggregation on the is_boundary flag.
WITH batting AS (
    SELECT
        batter,
        SUM(runs_off_bat)                                           AS runs,
        SUM(CASE WHEN is_wide = 0 THEN 1 ELSE 0 END)                AS balls_faced,
        SUM(CASE WHEN is_boundary = 1 THEN runs_off_bat ELSE 0 END) AS boundary_runs,
        SUM(is_boundary)                                            AS boundaries
    FROM deliveries
    GROUP BY batter
)
SELECT
    batter,
    runs,
    balls_faced,
    boundaries,
    boundary_runs,
    ROUND(100.0 * boundary_runs / runs, 2)  AS boundary_run_pct,
    ROUND(100.0 * boundaries / balls_faced, 2) AS boundary_ball_pct
FROM batting
WHERE runs >= 1000
ORDER BY boundary_run_pct DESC
LIMIT 20;


-- @query most_sixes
-- @title Most sixes and fours
-- @question Which batters hit the most sixes and fours in IPL history?
SELECT
    batter,
    SUM(CASE WHEN runs_off_bat = 6 AND is_boundary = 1 THEN 1 ELSE 0 END) AS sixes,
    SUM(CASE WHEN runs_off_bat = 4 AND is_boundary = 1 THEN 1 ELSE 0 END) AS fours
FROM deliveries
GROUP BY batter
ORDER BY sixes DESC
LIMIT 15;
