-- ===========================================================================
-- 01_team_performance.sql
-- Team-level performance: season volume, win rates, and toss impact.
-- Run with: python -m src.run_queries
-- ===========================================================================

-- @query matches_per_season
-- @title Matches played per season
-- @question How many IPL matches were played each season, and at how many grounds?
SELECT
    season_year,
    COUNT(*)              AS matches,
    COUNT(DISTINCT venue) AS venues,
    MIN(date)             AS first_match,
    MAX(date)             AS last_match
FROM matches
GROUP BY season_year
ORDER BY season_year;


-- @query team_win_pct_by_season
-- @title Top three teams by win percentage each season
-- @question Which franchises had the best win rate in each season?
-- Technique: two CTEs + RANK() window function.
WITH team_matches AS (
    SELECT match_id, season_year, team1 AS team FROM matches
    UNION ALL
    SELECT match_id, season_year, team2 AS team FROM matches
),
team_results AS (
    SELECT
        tm.season_year,
        tm.team,
        COUNT(*) AS scheduled_matches,
        SUM(CASE WHEN m.result_type <> 'no_result' THEN 1 ELSE 0 END) AS decided_matches,
        SUM(CASE WHEN m.winner = tm.team THEN 1 ELSE 0 END)           AS wins
    FROM team_matches tm
    JOIN matches m ON m.match_id = tm.match_id
    GROUP BY tm.season_year, tm.team
),
ranked AS (
    SELECT
        season_year,
        team,
        scheduled_matches,
        decided_matches,
        wins,
        ROUND(100.0 * wins / NULLIF(decided_matches, 0), 2) AS win_pct,
        RANK() OVER (
            PARTITION BY season_year
            ORDER BY 1.0 * wins / NULLIF(decided_matches, 0) DESC
        ) AS season_rank
    FROM team_results
)
SELECT season_year, season_rank, team, scheduled_matches, decided_matches, wins, win_pct
FROM ranked
WHERE season_rank <= 3
ORDER BY season_year, season_rank;


-- @query overall_team_win_pct
-- @title All-time win percentage by franchise
-- @question Which franchise has the best all-time win rate?
-- Technique: CTE + conditional aggregation.
WITH team_matches AS (
    SELECT match_id, team1 AS team FROM matches
    UNION ALL
    SELECT match_id, team2 AS team FROM matches
),
summary AS (
    SELECT
        tm.team,
        COUNT(*) AS scheduled_matches,
        SUM(CASE WHEN m.result_type <> 'no_result' THEN 1 ELSE 0 END) AS decided_matches,
        SUM(CASE WHEN m.winner = tm.team THEN 1 ELSE 0 END)           AS wins,
        SUM(CASE WHEN m.result_type = 'no_result' THEN 1 ELSE 0 END)  AS no_results
    FROM team_matches tm
    JOIN matches m ON m.match_id = tm.match_id
    GROUP BY tm.team
)
SELECT
    team,
    scheduled_matches,
    decided_matches,
    wins,
    decided_matches - wins                               AS losses,
    no_results,
    ROUND(100.0 * wins / NULLIF(decided_matches, 0), 2)  AS win_pct
FROM summary
ORDER BY win_pct DESC, wins DESC;


-- @query toss_impact
-- @title Does winning the toss help?
-- @question How often does the toss winner also win the match, by toss decision?
-- Technique: CTE + conditional aggregation.
WITH decided AS (
    SELECT match_id, toss_winner, toss_decision, winner
    FROM matches
    WHERE result_type <> 'no_result'
)
SELECT
    toss_decision,
    COUNT(*)                                                       AS matches,
    SUM(CASE WHEN winner = toss_winner THEN 1 ELSE 0 END)          AS toss_winner_wins,
    ROUND(100.0 * SUM(CASE WHEN winner = toss_winner THEN 1 ELSE 0 END) / COUNT(*), 2)
                                                                   AS toss_winner_win_pct
FROM decided
GROUP BY toss_decision
ORDER BY toss_winner_win_pct DESC;


-- @query toss_decision_trend
-- @title Toss decision trend by season
-- @question How has the bat-first vs field-first toss decision changed over time?
-- Technique: CTE + RANK() window function.
WITH decisions AS (
    SELECT
        season_year,
        toss_decision,
        COUNT(*)                                             AS matches,
        SUM(CASE WHEN winner = toss_winner THEN 1 ELSE 0 END) AS toss_winner_wins
    FROM matches
    WHERE result_type <> 'no_result'
    GROUP BY season_year, toss_decision
)
SELECT
    season_year,
    toss_decision,
    matches,
    toss_winner_wins,
    ROUND(100.0 * toss_winner_wins / matches, 2) AS win_pct,
    RANK() OVER (
        PARTITION BY season_year
        ORDER BY 1.0 * toss_winner_wins / matches DESC
    ) AS decision_rank
FROM decisions
ORDER BY season_year, decision_rank;
