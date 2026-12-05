-- ===========================================================================
-- 03_bowling_analysis.sql
-- Bowling leaderboards: wickets, economy, dot balls, and best spells.
-- Run with: python -m src.run_queries
-- ===========================================================================

-- @query top_wicket_takers
-- @title All-time top wicket takers
-- @question Who has taken the most IPL wickets (excluding run outs)?
-- Technique: CTE that aggregates wickets per innings, then sums them.
WITH spells AS (
    SELECT
        bowler,
        match_id,
        innings,
        SUM(
            CASE
                WHEN is_wicket = 1
                 AND wicket_type NOT IN ('run out', 'obstructing the field', 'retired hurt', 'retired out')
                THEN 1 ELSE 0
            END
        ) AS wickets
    FROM deliveries
    GROUP BY bowler, match_id, innings
)
SELECT
    bowler,
    SUM(wickets)                              AS wickets,
    COUNT(*)                                  AS innings_bowled,
    ROUND(1.0 * SUM(wickets) / COUNT(*), 2)   AS wickets_per_innings
FROM spells
GROUP BY bowler
ORDER BY wickets DESC
LIMIT 15;


-- @query bowler_economy
-- @title Best career economy rates (minimum 100 overs)
-- @question Which bowlers concede the fewest runs per over?
-- Technique: CTE + minimum legal-ball filter.
WITH bowling AS (
    SELECT
        bowler,
        SUM(is_legal_ball) AS legal_balls,
        SUM(bowler_runs)   AS runs_conceded
    FROM deliveries
    GROUP BY bowler
)
SELECT
    bowler,
    legal_balls,
    ROUND(legal_balls / 6.0, 1)                  AS overs,
    runs_conceded,
    ROUND(runs_conceded * 6.0 / legal_balls, 2)  AS economy
FROM bowling
WHERE legal_balls >= 600
ORDER BY economy ASC
LIMIT 20;


-- @query dot_ball_percentage
-- @title Highest dot-ball percentages (minimum 100 overs)
-- @question Which bowlers build the most pressure with dot balls?
-- Technique: CTE + ratio of dot balls to legal balls.
WITH bowling AS (
    SELECT
        bowler,
        SUM(is_legal_ball) AS legal_balls,
        SUM(is_dot_ball)   AS dot_balls
    FROM deliveries
    GROUP BY bowler
)
SELECT
    bowler,
    legal_balls,
    dot_balls,
    ROUND(100.0 * dot_balls / legal_balls, 2) AS dot_ball_pct
FROM bowling
WHERE legal_balls >= 600
ORDER BY dot_ball_pct DESC
LIMIT 20;


-- @query best_bowling_figures
-- @title Best bowling figures in an innings
-- @question Which bowlers produced the best single-innings figures?
-- Technique: CTE + ROW_NUMBER() to pick the best spell per innings.
WITH spells AS (
    SELECT
        bowler,
        match_id,
        innings,
        SUM(
            CASE
                WHEN is_wicket = 1
                 AND wicket_type NOT IN ('run out', 'obstructing the field', 'retired hurt', 'retired out')
                THEN 1 ELSE 0
            END
        )                AS wickets,
        SUM(bowler_runs) AS runs_conceded,
        SUM(is_legal_ball) AS legal_balls
    FROM deliveries
    GROUP BY bowler, match_id, innings
),
ranked AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY match_id, innings
            ORDER BY wickets DESC, runs_conceded ASC
        ) AS spell_rank
    FROM spells
    WHERE legal_balls >= 12
)
SELECT match_id, innings, bowler, wickets, runs_conceded, legal_balls
FROM ranked
WHERE spell_rank = 1 AND wickets >= 5
ORDER BY wickets DESC, runs_conceded ASC
LIMIT 20;


-- @query wickets_by_type
-- @title How batters get out
-- @question What is the distribution of dismissal types in the IPL?
-- Technique: window function for the percentage share.
SELECT
    wicket_type,
    COUNT(*)                                          AS wickets,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_of_wickets
FROM deliveries
WHERE is_wicket = 1
GROUP BY wicket_type
ORDER BY wickets DESC;
