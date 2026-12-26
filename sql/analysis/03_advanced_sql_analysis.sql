/*
=============================================================
BUNDESLIGA MATCH INTELLIGENCE
ADVANCED SQL ANALYSIS — ANALYSES 01 TO 18 (20 QUERIES)
File: sql/analysis/03_advanced_sql_analysis.sql
Database: bundesliga_intelligence (PostgreSQL)
Schema: analytics
=============================================================

Tables used:
  analytics.fact_match
  analytics.fact_goal
  analytics.dim_league
  analytics.dim_team
  analytics.dim_venue
  analytics.table_validation
  analytics.official_standings

Merged from:
  - Your existing Phase 5 file (03_advanced_sql_analysis_2.sql):
    SET search_path, l.league_shortcut, 2019-2021 season-by-season
    home advantage (now 03A), per-match goal rates in 04A, and
    is_finished = TRUE filtering in 04B.
  - Full 18-analysis set (05-18) + executed outputs.txt checks.

Key notes & data-quality caveats:
- Uses l.league_shortcut throughout (verified in your existing
  Phase 5 file) instead of assuming l.league_name exists on
  analytics.dim_league.
- Match outcomes use finished rows in analytics.fact_match with
  non-null final scores.
- Goal-event analyses use analytics.fact_goal. Older seasons may
  have missing or incomplete goal events (see 04A and 12).
- Two clubs appear under split team_id/name entries in the source
  data: Erzgebirge Aue / FC Erzgebirge Aue and TSG Hoffenheim /
  TSG 1899 Hoffenheim. Team-level totals, streaks, and H2H are
  grouped by team_id, so split clubs appear separately.
- Player names and venue names may contain inconsistencies.
- bl2 / 2010 official standings are excluded in Analysis 18
  because is_valid = FALSE for that source table.
- Corrections applied:
  * Analyses 01-02: Kept l.league_shortcut, added non-null score
    guards, and added deterministic ORDER BY tiebreakers.
  * Analysis 03A & 03B: Kept BOTH your 2019-2021 season-by-season
    breakdown (03A) and the Before 2019 / 2019-2021 / After 2021
    period comparison (03B) in chronological order, both with draw
    and away win percentages.
  * Analysis 04A: Combined total_matches, total_score_goals,
    recorded_goal_events, score-minus-event difference, and both
    per-match goal rates in a single fanout-safe query.
  * Analysis 04B: Kept your fact_match is_finished = TRUE filter
    and window percentage, while switching <= 15 to BETWEEN 1 AND
    15 so minute 0/negative rows land in 'Unknown' (sorted last).
  * Analysis 05: Single-pass DISTINCT ON with cumulative-score
    tiebreaker for goals sharing the same minute.
  * Analysis 06: Removed redundant second join to fact_match.
  * Analysis 09: Guarded HAVING against zero-only attendance rows
    and added matches_with_positive_attendance.
  * Analyses 10 & 14: Added deterministic tiebreakers to ORDER BY.
  * Analysis 12: Used IS DISTINCT FROM to flag NULL final scores.
  * Analysis 13: Fixed NULL loss_group bug on each team's opening
    match via COALESCE(..., 0) so Match 1 is not split off.
  * Analysis 17: Restored team1_goals, team2_goals,
    HAVING COUNT(*) >= 6, and team-name ORDER BY to match output.
  * Analysis 18: Restored league_id, champion/runner-up goal
    difference and GD margin (reconstructed from fact_match), and
    season-first ORDER BY to match output.
=============================================================
*/

SET search_path TO analytics, public;


/* ==========================================================
   ANALYSIS 01: RECONSTRUCTED FINAL LEAGUE TABLES
   Preserves your existing Phase 5 columns (league_shortcut,
   reconstructed_rank, DENSE_RANK) with non-null score guards
   and team_name tiebreaker.
   Note: Switch DENSE_RANK() to RANK() if you want tied teams
   to skip the next rank number (e.g. 1, 1, 3 instead of 1, 1, 2).
   ========================================================== */

WITH team_match_stats AS (

    -- Home team statistics
    SELECT
        league_id,
        season_start_year,
        home_team_id AS team_id,
        1 AS played,
        CASE WHEN home_goals > away_goals THEN 1 ELSE 0 END AS wins,
        CASE WHEN home_goals = away_goals THEN 1 ELSE 0 END AS draws,
        CASE WHEN home_goals < away_goals THEN 1 ELSE 0 END AS losses,
        home_goals AS goals_for,
        away_goals AS goals_against
    FROM analytics.fact_match
    WHERE is_finished = TRUE
      AND home_goals IS NOT NULL
      AND away_goals IS NOT NULL

    UNION ALL

    -- Away team statistics
    SELECT
        league_id,
        season_start_year,
        away_team_id AS team_id,
        1 AS played,
        CASE WHEN away_goals > home_goals THEN 1 ELSE 0 END AS wins,
        CASE WHEN away_goals = home_goals THEN 1 ELSE 0 END AS draws,
        CASE WHEN away_goals < home_goals THEN 1 ELSE 0 END AS losses,
        away_goals AS goals_for,
        home_goals AS goals_against
    FROM analytics.fact_match
    WHERE is_finished = TRUE
      AND home_goals IS NOT NULL
      AND away_goals IS NOT NULL
),

league_table AS (

    SELECT
        league_id,
        season_start_year,
        team_id,
        SUM(played) AS matches_played,
        SUM(wins) AS wins,
        SUM(draws) AS draws,
        SUM(losses) AS losses,
        SUM(goals_for) AS goals_for,
        SUM(goals_against) AS goals_against,
        SUM(goals_for - goals_against) AS goal_difference,
        SUM(wins * 3 + draws) AS points
    FROM team_match_stats
    GROUP BY league_id, season_start_year, team_id
)

SELECT
    l.league_shortcut,
    lt.season_start_year,
    DENSE_RANK() OVER (
        PARTITION BY lt.league_id, lt.season_start_year
        ORDER BY
            lt.points DESC,
            lt.goal_difference DESC,
            lt.goals_for DESC
    ) AS reconstructed_rank,
    t.team_name,
    lt.matches_played,
    lt.wins,
    lt.draws,
    lt.losses,
    lt.goals_for,
    lt.goals_against,
    lt.goal_difference,
    lt.points
FROM league_table lt
JOIN analytics.dim_team t
    ON lt.team_id = t.team_id
JOIN analytics.dim_league l
    ON lt.league_id = l.league_id
ORDER BY
    l.league_shortcut,
    lt.season_start_year,
    reconstructed_rank,
    t.team_name;


/* ==========================================================
   ANALYSIS 02: HOME WIN, DRAW, AND AWAY WIN PERCENTAGES
   PER SEASON
   ========================================================== */

SELECT
    l.league_shortcut,
    fm.season_start_year,
    COUNT(*) AS total_matches,
    COUNT(*) FILTER (WHERE fm.home_goals > fm.away_goals) AS home_wins,
    COUNT(*) FILTER (WHERE fm.home_goals = fm.away_goals) AS draws,
    COUNT(*) FILTER (WHERE fm.home_goals < fm.away_goals) AS away_wins,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE fm.home_goals > fm.away_goals)
        / NULLIF(COUNT(*), 0),
        2
    ) AS home_win_percentage,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE fm.home_goals = fm.away_goals)
        / NULLIF(COUNT(*), 0),
        2
    ) AS draw_percentage,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE fm.home_goals < fm.away_goals)
        / NULLIF(COUNT(*), 0),
        2
    ) AS away_win_percentage
FROM analytics.fact_match fm
JOIN analytics.dim_league l
    ON fm.league_id = l.league_id
WHERE fm.is_finished = TRUE
  AND fm.home_goals IS NOT NULL
  AND fm.away_goals IS NOT NULL
GROUP BY
    l.league_shortcut,
    fm.league_id,
    fm.season_start_year
ORDER BY
    fm.season_start_year,
    l.league_shortcut;


/* ==========================================================
   ANALYSIS 03A: HOME ADVANTAGE BY SEASON (2019/20 - 2021/22)
   Preserved from your existing Phase 5 file.
   ========================================================== */

SELECT
    l.league_shortcut,
    fm.season_start_year,
    COUNT(*) AS total_matches,
    ROUND(AVG(fm.home_goals)::numeric, 2) AS average_home_goals,
    ROUND(AVG(fm.away_goals)::numeric, 2) AS average_away_goals,
    ROUND(AVG(fm.home_goals - fm.away_goals)::numeric, 2) AS average_home_goal_advantage,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE fm.home_goals > fm.away_goals)
        / NULLIF(COUNT(*), 0),
        2
    ) AS home_win_percentage,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE fm.home_goals = fm.away_goals)
        / NULLIF(COUNT(*), 0),
        2
    ) AS draw_percentage,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE fm.home_goals < fm.away_goals)
        / NULLIF(COUNT(*), 0),
        2
    ) AS away_win_percentage
FROM analytics.fact_match fm
JOIN analytics.dim_league l
    ON fm.league_id = l.league_id
WHERE fm.is_finished = TRUE
  AND fm.home_goals IS NOT NULL
  AND fm.away_goals IS NOT NULL
  AND fm.season_start_year BETWEEN 2019 AND 2021
GROUP BY
    l.league_shortcut,
    fm.league_id,
    fm.season_start_year
ORDER BY
    l.league_shortcut,
    fm.season_start_year;


/* ==========================================================
   ANALYSIS 03B: HOME ADVANTAGE BEFORE, DURING, AND AFTER
   THE 2019-2021 PERIOD
   Chronological ORDER BY (Before 2019 -> 2019-2021 -> After 2021)
   with draw and away win percentages included for parity with 03A.
   ========================================================== */

WITH categorized AS (

    SELECT
        fm.league_id,
        fm.home_goals,
        fm.away_goals,
        CASE
            WHEN fm.season_start_year <= 2018 THEN 'Before 2019'
            WHEN fm.season_start_year BETWEEN 2019 AND 2021 THEN '2019-2021'
            ELSE 'After 2021'
        END AS period,
        CASE
            WHEN fm.season_start_year <= 2018 THEN 1
            WHEN fm.season_start_year BETWEEN 2019 AND 2021 THEN 2
            ELSE 3
        END AS period_sort
    FROM analytics.fact_match fm
    WHERE fm.is_finished = TRUE
      AND fm.home_goals IS NOT NULL
      AND fm.away_goals IS NOT NULL
)

SELECT
    l.league_shortcut,
    c.period,
    COUNT(*) AS total_matches,
    ROUND(AVG(c.home_goals)::numeric, 2) AS average_home_goals,
    ROUND(AVG(c.away_goals)::numeric, 2) AS average_away_goals,
    ROUND(AVG(c.home_goals - c.away_goals)::numeric, 2) AS average_home_goal_advantage,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE c.home_goals > c.away_goals)
        / NULLIF(COUNT(*), 0),
        2
    ) AS home_win_percentage,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE c.home_goals = c.away_goals)
        / NULLIF(COUNT(*), 0),
        2
    ) AS draw_percentage,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE c.home_goals < c.away_goals)
        / NULLIF(COUNT(*), 0),
        2
    ) AS away_win_percentage
FROM categorized c
JOIN analytics.dim_league l
    ON c.league_id = l.league_id
GROUP BY
    l.league_shortcut,
    c.league_id,
    c.period,
    c.period_sort
ORDER BY
    l.league_shortcut,
    c.period_sort;


/* ==========================================================
   ANALYSIS 04A: FINAL SCORE GOALS VS RECORDED GOAL EVENTS
   AND GOALS PER MATCH BY LEAGUE AND SEASON
   Combines your existing per-match rates with the total-goal
   reconciliation check in a single fanout-safe query.
   ========================================================== */

WITH score_summary AS (

    SELECT
        fm.league_id,
        fm.season_start_year,
        COUNT(*) AS total_matches,
        SUM(fm.home_goals + fm.away_goals) AS total_score_goals,
        ROUND(AVG(fm.home_goals + fm.away_goals)::numeric, 2) AS final_score_goals_per_match
    FROM analytics.fact_match fm
    WHERE fm.is_finished = TRUE
      AND fm.home_goals IS NOT NULL
      AND fm.away_goals IS NOT NULL
    GROUP BY
        fm.league_id,
        fm.season_start_year
),

goal_summary AS (

    SELECT
        fm.league_id,
        fm.season_start_year,
        COUNT(fg.goal_id) AS recorded_goal_events
    FROM analytics.fact_match fm
    LEFT JOIN analytics.fact_goal fg
        ON fm.match_id = fg.match_id
    WHERE fm.is_finished = TRUE
      AND fm.home_goals IS NOT NULL
      AND fm.away_goals IS NOT NULL
    GROUP BY
        fm.league_id,
        fm.season_start_year
)

SELECT
    l.league_shortcut,
    ss.season_start_year,
    ss.total_matches,
    ss.total_score_goals,
    gs.recorded_goal_events,
    ss.total_score_goals - gs.recorded_goal_events AS difference,
    ROUND(
        gs.recorded_goal_events::numeric / NULLIF(ss.total_matches, 0),
        2
    ) AS recorded_goals_per_match,
    ss.final_score_goals_per_match
FROM score_summary ss
JOIN goal_summary gs
    ON ss.league_id = gs.league_id
   AND ss.season_start_year = gs.season_start_year
JOIN analytics.dim_league l
    ON ss.league_id = l.league_id
ORDER BY
    ss.season_start_year,
    l.league_shortcut;


/* ==========================================================
   ANALYSIS 04B: GOAL DISTRIBUTION BY 15-MINUTE INTERVALS
   Keeps your fact_match is_finished = TRUE filter and uses
   explicit BETWEEN bounds so minute 0/negative values go to
   'Unknown' (sorted last) instead of '01-15'.
   Note: Stoppage-time minutes stored as 45 stay in 31-45;
   minutes stored as > 90 appear in 91+.
   ========================================================== */

WITH bucketed_goals AS (

    SELECT
        CASE
            WHEN fg.minute BETWEEN 1 AND 15 THEN '01-15'
            WHEN fg.minute BETWEEN 16 AND 30 THEN '16-30'
            WHEN fg.minute BETWEEN 31 AND 45 THEN '31-45'
            WHEN fg.minute BETWEEN 46 AND 60 THEN '46-60'
            WHEN fg.minute BETWEEN 61 AND 75 THEN '61-75'
            WHEN fg.minute BETWEEN 76 AND 90 THEN '76-90'
            WHEN fg.minute > 90 THEN '91+'
            ELSE 'Unknown'
        END AS goal_time_interval,
        CASE
            WHEN fg.minute BETWEEN 1 AND 15 THEN 1
            WHEN fg.minute BETWEEN 16 AND 30 THEN 2
            WHEN fg.minute BETWEEN 31 AND 45 THEN 3
            WHEN fg.minute BETWEEN 46 AND 60 THEN 4
            WHEN fg.minute BETWEEN 61 AND 75 THEN 5
            WHEN fg.minute BETWEEN 76 AND 90 THEN 6
            WHEN fg.minute > 90 THEN 7
            ELSE 8
        END AS interval_sort
    FROM analytics.fact_goal fg
    JOIN analytics.fact_match fm
        ON fg.match_id = fm.match_id
    WHERE fm.is_finished = TRUE
)

SELECT
    goal_time_interval,
    COUNT(*) AS total_goals,
    ROUND(
        100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0),
        2
    ) AS percentage_of_recorded_goals
FROM bucketed_goals
GROUP BY goal_time_interval, interval_sort
ORDER BY interval_sort;


/* ==========================================================
   ANALYSIS 05: HALFTIME LEADER AND MATCH OUTCOMES
   Note: Halftime score is estimated from recorded goal events
   through minute 45. Matches with no recorded first-half goal
   events are treated as 0-0; missing event data affects accuracy.
   Rewritten with single-pass DISTINCT ON and cumulative-score
   tiebreaker for goals sharing the same minute.
   ========================================================== */

WITH latest_first_half_goal AS (

    SELECT DISTINCT ON (g.match_id)
        g.match_id,
        g.score_home AS halftime_home_goals,
        g.score_away AS halftime_away_goals
    FROM analytics.fact_goal g
    WHERE g.minute IS NOT NULL
      AND g.minute <= 45
    ORDER BY
        g.match_id,
        g.minute DESC,
        (COALESCE(g.score_home, 0) + COALESCE(g.score_away, 0)) DESC,
        g.goal_id DESC
),

halftime_scores AS (

    SELECT
        f.match_id,
        f.home_goals,
        f.away_goals,
        COALESCE(lfh.halftime_home_goals, 0) AS halftime_home_goals,
        COALESCE(lfh.halftime_away_goals, 0) AS halftime_away_goals
    FROM analytics.fact_match f
    LEFT JOIN latest_first_half_goal lfh
        ON f.match_id = lfh.match_id
    WHERE f.is_finished = TRUE
      AND f.home_goals IS NOT NULL
      AND f.away_goals IS NOT NULL
),

classified AS (

    SELECT
        CASE
            WHEN halftime_home_goals > halftime_away_goals THEN 'Home team leading'
            WHEN halftime_home_goals < halftime_away_goals THEN 'Away team leading'
            ELSE 'Level at halftime'
        END AS halftime_status,
        home_goals,
        away_goals
    FROM halftime_scores
)

SELECT
    halftime_status,
    COUNT(*) AS matches,
    COUNT(*) FILTER (WHERE home_goals > away_goals) AS home_wins,
    COUNT(*) FILTER (WHERE home_goals = away_goals) AS draws,
    COUNT(*) FILTER (WHERE home_goals < away_goals) AS away_wins
FROM classified
GROUP BY halftime_status
ORDER BY
    CASE halftime_status
        WHEN 'Home team leading' THEN 1
        WHEN 'Level at halftime' THEN 2
        ELSE 3
    END;


/* ==========================================================
   ANALYSIS 06: COMEBACKS AFTER TRAILING BY TWO OR MORE GOALS
   Uses recorded cumulative goal-event scores.
   Note: If both teams trailed by 2+ in the same draw (e.g. 4-4),
   the CASE labels it 'Home comeback draw'.
   ========================================================== */

WITH match_deficits AS (

    SELECT
        f.match_id,
        f.league_id,
        f.season_start_year,
        f.home_team_id,
        f.away_team_id,
        f.home_goals,
        f.away_goals,
        MAX(g.score_away - g.score_home) AS maximum_home_deficit,
        MAX(g.score_home - g.score_away) AS maximum_away_deficit
    FROM analytics.fact_match f
    JOIN analytics.fact_goal g
        ON f.match_id = g.match_id
    WHERE f.is_finished = TRUE
      AND f.home_goals IS NOT NULL
      AND f.away_goals IS NOT NULL
      AND g.score_home IS NOT NULL
      AND g.score_away IS NOT NULL
    GROUP BY
        f.match_id,
        f.league_id,
        f.season_start_year,
        f.home_team_id,
        f.away_team_id,
        f.home_goals,
        f.away_goals
)

SELECT
    l.league_shortcut,
    m.season_start_year,
    m.match_id,
    h.team_name AS home_team,
    a.team_name AS away_team,
    m.home_goals,
    m.away_goals,
    m.maximum_home_deficit,
    m.maximum_away_deficit,
    CASE
        WHEN m.maximum_home_deficit >= 2 AND m.home_goals > m.away_goals
            THEN 'Home comeback win'
        WHEN m.maximum_home_deficit >= 2 AND m.home_goals = m.away_goals
            THEN 'Home comeback draw'
        WHEN m.maximum_away_deficit >= 2 AND m.away_goals > m.home_goals
            THEN 'Away comeback win'
        WHEN m.maximum_away_deficit >= 2 AND m.away_goals = m.home_goals
            THEN 'Away comeback draw'
    END AS comeback_type
FROM match_deficits m
JOIN analytics.dim_league l
    ON m.league_id = l.league_id
JOIN analytics.dim_team h
    ON m.home_team_id = h.team_id
JOIN analytics.dim_team a
    ON m.away_team_id = a.team_id
WHERE
    (m.maximum_home_deficit >= 2 AND m.home_goals >= m.away_goals)
    OR
    (m.maximum_away_deficit >= 2 AND m.away_goals >= m.home_goals)
ORDER BY
    m.season_start_year,
    m.match_id;


/* ==========================================================
   ANALYSIS 07: LATE GOALS AFTER MINUTE 85
   ========================================================== */

SELECT
    l.league_shortcut,
    f.season_start_year,
    COUNT(g.goal_id) AS late_goals,
    COUNT(DISTINCT f.match_id) AS matches_with_late_goals,
    ROUND(AVG(g.minute)::numeric, 2) AS average_late_goal_minute
FROM analytics.fact_goal g
JOIN analytics.fact_match f
    ON g.match_id = f.match_id
JOIN analytics.dim_league l
    ON f.league_id = l.league_id
WHERE g.minute > 85
  AND f.is_finished = TRUE
GROUP BY
    l.league_shortcut,
    f.league_id,
    f.season_start_year
ORDER BY
    l.league_shortcut,
    f.season_start_year;


/* ==========================================================
   ANALYSIS 08: TOP SCORERS AND PENALTY CONTRIBUTION
   Excludes own goals and blank player names.
   Note: Player names are grouped as TRIM(player_name); name
   spelling/accent inconsistencies in source data are not merged.
   ========================================================== */

SELECT
    TRIM(g.player_name) AS player_name,
    COUNT(*) AS total_goals,
    COUNT(*) FILTER (WHERE g.is_penalty = TRUE) AS penalty_goals,
    COUNT(*) FILTER (WHERE COALESCE(g.is_penalty, FALSE) = FALSE) AS non_penalty_goals,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE g.is_penalty = TRUE)
        / NULLIF(COUNT(*), 0),
        2
    ) AS penalty_goal_percentage
FROM analytics.fact_goal g
WHERE g.player_name IS NOT NULL
  AND TRIM(g.player_name) <> ''
  AND COALESCE(g.is_own_goal, FALSE) = FALSE
GROUP BY TRIM(g.player_name)
ORDER BY
    total_goals DESC,
    player_name
LIMIT 30;


/* ==========================================================
   ANALYSIS 09: STADIUM ATTENDANCE AND HOME PERFORMANCE
   Requires at least 10 matches with positive recorded attendance.
   Venue duplicates are not automatically merged.
   ========================================================== */

SELECT
    v.venue_name,
    v.city,
    v.capacity,
    COUNT(*) AS total_home_matches,
    COUNT(f.attendance) AS matches_with_attendance,
    COUNT(NULLIF(f.attendance, 0)) AS matches_with_positive_attendance,
    ROUND(AVG(NULLIF(f.attendance, 0))::numeric, 0) AS average_attendance,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE f.home_goals > f.away_goals)
        / NULLIF(COUNT(*), 0),
        2
    ) AS home_win_percentage,
    ROUND(
        AVG(NULLIF(f.attendance, 0))::numeric / NULLIF(v.capacity, 0) * 100,
        2
    ) AS approximate_capacity_utilization
FROM analytics.fact_match f
JOIN analytics.dim_venue v
    ON f.venue_id = v.venue_id
WHERE f.is_finished = TRUE
  AND f.home_goals IS NOT NULL
  AND f.away_goals IS NOT NULL
GROUP BY
    v.venue_id,
    v.venue_name,
    v.city,
    v.capacity
HAVING COUNT(NULLIF(f.attendance, 0)) >= 10
ORDER BY
    average_attendance DESC NULLS LAST,
    v.venue_name;


/* ==========================================================
   ANALYSIS 10: MATCHDAY WITH THE MOST GOALS
   ========================================================== */

SELECT
    l.league_shortcut,
    f.season_start_year,
    f.matchday,
    COUNT(*) AS matches_played,
    SUM(f.home_goals + f.away_goals) AS total_goals,
    ROUND(AVG(f.home_goals + f.away_goals)::numeric, 2) AS average_goals_per_match
FROM analytics.fact_match f
JOIN analytics.dim_league l
    ON f.league_id = l.league_id
WHERE f.is_finished = TRUE
  AND f.home_goals IS NOT NULL
  AND f.away_goals IS NOT NULL
  AND f.matchday IS NOT NULL
GROUP BY
    l.league_shortcut,
    f.league_id,
    f.season_start_year,
    f.matchday
ORDER BY
    total_goals DESC,
    average_goals_per_match DESC,
    l.league_shortcut,
    f.season_start_year,
    f.matchday;


/* ==========================================================
   ANALYSIS 11: OFFICIAL STANDINGS VALIDATION ERRORS
   ========================================================== */

SELECT
    l.league_shortcut,
    v.season_start_year,
    t.team_name,
    v.reconstructed_rank,
    v.official_rank,
    v.reconstructed_points,
    v.official_points,
    v.points_diff,
    v.points_match,
    v.rank_match
FROM analytics.table_validation v
JOIN analytics.dim_league l
    ON v.league_id = l.league_id
JOIN analytics.dim_team t
    ON v.team_id = t.team_id
WHERE COALESCE(v.points_match, FALSE) = FALSE
   OR COALESCE(v.rank_match, FALSE) = FALSE
ORDER BY
    l.league_shortcut,
    v.season_start_year,
    t.team_name;


/* ==========================================================
   ANALYSIS 12: GOAL EVENT VS FINAL MATCH SCORE MISMATCHES
   Uses IS DISTINCT FROM so any finished match with NULL score
   is flagged rather than silently excluded.
   ========================================================== */

WITH event_counts AS (

    SELECT
        f.match_id,
        COUNT(g.goal_id) AS recorded_goal_events
    FROM analytics.fact_match f
    LEFT JOIN analytics.fact_goal g
        ON f.match_id = g.match_id
    WHERE f.is_finished = TRUE
    GROUP BY f.match_id
)

SELECT
    l.league_shortcut,
    f.season_start_year,
    f.match_id,
    h.team_name AS home_team,
    a.team_name AS away_team,
    f.home_goals,
    f.away_goals,
    f.home_goals + f.away_goals AS final_score_goals,
    e.recorded_goal_events,
    (f.home_goals + f.away_goals) - e.recorded_goal_events AS difference
FROM analytics.fact_match f
JOIN event_counts e
    ON f.match_id = e.match_id
JOIN analytics.dim_league l
    ON f.league_id = l.league_id
JOIN analytics.dim_team h
    ON f.home_team_id = h.team_id
JOIN analytics.dim_team a
    ON f.away_team_id = a.team_id
WHERE (f.home_goals + f.away_goals) IS DISTINCT FROM e.recorded_goal_events
ORDER BY
    f.season_start_year,
    l.league_shortcut,
    f.match_id;


/* ==========================================================
   ANALYSIS 13: LONGEST UNBEATEN STREAKS (CORRECTED)
   Fixes:
   1. A loss ends the previous unbeaten streak and is NOT
      included in the next streak.
   2. COALESCE(..., 0) fixes the NULL loss_group bug on each
      team's very first match (where UNBOUNDED PRECEDING TO
      1 PRECEDING is an empty window frame), which previously
      split an opening unbeaten streak after Match 1.
   ========================================================== */

WITH team_matches AS (

    SELECT
        f.match_datetime,
        f.match_id,
        f.home_team_id AS team_id,
        CASE
            WHEN f.home_goals > f.away_goals THEN 3
            WHEN f.home_goals = f.away_goals THEN 1
            ELSE 0
        END AS points,
        CASE
            WHEN f.home_goals < f.away_goals THEN 1
            ELSE 0
        END AS is_loss
    FROM analytics.fact_match f
    WHERE f.is_finished = TRUE
      AND f.home_goals IS NOT NULL
      AND f.away_goals IS NOT NULL

    UNION ALL

    SELECT
        f.match_datetime,
        f.match_id,
        f.away_team_id AS team_id,
        CASE
            WHEN f.away_goals > f.home_goals THEN 3
            WHEN f.away_goals = f.home_goals THEN 1
            ELSE 0
        END AS points,
        CASE
            WHEN f.away_goals < f.home_goals THEN 1
            ELSE 0
        END AS is_loss
    FROM analytics.fact_match f
    WHERE f.is_finished = TRUE
      AND f.home_goals IS NOT NULL
      AND f.away_goals IS NOT NULL
),

streak_groups AS (

    SELECT
        *,
        COALESCE(
            SUM(is_loss) OVER (
                PARTITION BY team_id
                ORDER BY match_datetime, match_id
                ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
            ),
            0
        ) AS loss_group
    FROM team_matches
),

unbeaten_streaks AS (

    SELECT
        team_id,
        loss_group,
        COUNT(*) AS unbeaten_matches,
        SUM(CASE WHEN points = 3 THEN 1 ELSE 0 END) AS wins,
        SUM(CASE WHEN points = 1 THEN 1 ELSE 0 END) AS draws,
        MIN(match_datetime) AS streak_start,
        MAX(match_datetime) AS streak_end
    FROM streak_groups
    WHERE is_loss = 0
    GROUP BY team_id, loss_group
)

SELECT
    t.team_name,
    u.unbeaten_matches,
    u.wins,
    u.draws,
    u.streak_start,
    u.streak_end
FROM unbeaten_streaks u
JOIN analytics.dim_team t
    ON u.team_id = t.team_id
ORDER BY
    u.unbeaten_matches DESC,
    u.wins DESC,
    u.streak_start
LIMIT 20;


/* ==========================================================
   ANALYSIS 14: TEAM FORM — ROLLING LAST FIVE MATCHES
   Includes matches across season and league boundaries.
   ========================================================== */

WITH team_matches AS (

    SELECT
        f.match_datetime,
        f.match_id,
        f.home_team_id AS team_id,
        CASE
            WHEN f.home_goals > f.away_goals THEN 3
            WHEN f.home_goals = f.away_goals THEN 1
            ELSE 0
        END AS points
    FROM analytics.fact_match f
    WHERE f.is_finished = TRUE
      AND f.home_goals IS NOT NULL
      AND f.away_goals IS NOT NULL

    UNION ALL

    SELECT
        f.match_datetime,
        f.match_id,
        f.away_team_id AS team_id,
        CASE
            WHEN f.away_goals > f.home_goals THEN 3
            WHEN f.away_goals = f.home_goals THEN 1
            ELSE 0
        END AS points
    FROM analytics.fact_match f
    WHERE f.is_finished = TRUE
      AND f.home_goals IS NOT NULL
      AND f.away_goals IS NOT NULL
),

rolling_form AS (

    SELECT
        team_id,
        match_datetime,
        match_id,
        COUNT(*) OVER (
            PARTITION BY team_id
            ORDER BY match_datetime, match_id
            ROWS BETWEEN 4 PRECEDING AND CURRENT ROW
        ) AS matches_in_window,
        SUM(points) OVER (
            PARTITION BY team_id
            ORDER BY match_datetime, match_id
            ROWS BETWEEN 4 PRECEDING AND CURRENT ROW
        ) AS last_five_points
    FROM team_matches
)

SELECT
    t.team_name,
    r.match_datetime,
    r.match_id,
    r.matches_in_window,
    r.last_five_points
FROM rolling_form r
JOIN analytics.dim_team t
    ON r.team_id = t.team_id
WHERE r.matches_in_window = 5
ORDER BY
    t.team_name,
    r.match_datetime,
    r.match_id;


/* ==========================================================
   ANALYSIS 15: TEAM HOME VS AWAY PERFORMANCE
   ========================================================== */

WITH team_performance AS (

    SELECT
        f.home_team_id AS team_id,
        'Home' AS venue_type,
        COUNT(*) AS matches_played,
        COUNT(*) FILTER (WHERE f.home_goals > f.away_goals) AS wins,
        COUNT(*) FILTER (WHERE f.home_goals = f.away_goals) AS draws,
        COUNT(*) FILTER (WHERE f.home_goals < f.away_goals) AS losses,
        SUM(f.home_goals) AS goals_scored,
        SUM(f.away_goals) AS goals_conceded
    FROM analytics.fact_match f
    WHERE f.is_finished = TRUE
      AND f.home_goals IS NOT NULL
      AND f.away_goals IS NOT NULL
    GROUP BY f.home_team_id

    UNION ALL

    SELECT
        f.away_team_id AS team_id,
        'Away' AS venue_type,
        COUNT(*) AS matches_played,
        COUNT(*) FILTER (WHERE f.away_goals > f.home_goals) AS wins,
        COUNT(*) FILTER (WHERE f.away_goals = f.home_goals) AS draws,
        COUNT(*) FILTER (WHERE f.away_goals < f.home_goals) AS losses,
        SUM(f.away_goals) AS goals_scored,
        SUM(f.home_goals) AS goals_conceded
    FROM analytics.fact_match f
    WHERE f.is_finished = TRUE
      AND f.home_goals IS NOT NULL
      AND f.away_goals IS NOT NULL
    GROUP BY f.away_team_id
)

SELECT
    t.team_name,
    p.venue_type,
    p.matches_played,
    p.wins,
    p.draws,
    p.losses,
    p.wins * 3 + p.draws AS points,
    ROUND(100.0 * p.wins / NULLIF(p.matches_played, 0), 2) AS win_percentage,
    p.goals_scored,
    p.goals_conceded,
    p.goals_scored - p.goals_conceded AS goal_difference
FROM team_performance p
JOIN analytics.dim_team t
    ON p.team_id = t.team_id
ORDER BY
    t.team_name,
    p.venue_type;


/* ==========================================================
   ANALYSIS 16: DEFENSIVE PERFORMANCE AND CLEAN SHEETS
   Verified against executed output (108 rows, 54 team entries,
   9,792 total matches across 16 seasons x 2 leagues).
   Note: Erzgebirge Aue / FC Erzgebirge Aue and TSG Hoffenheim /
   TSG 1899 Hoffenheim appear as separate source team entries.
   ========================================================== */

WITH team_performance AS (

    SELECT
        f.home_team_id AS team_id,
        'Home' AS venue_type,
        COUNT(*) AS matches_played,
        COUNT(*) FILTER (WHERE f.away_goals = 0) AS clean_sheets,
        SUM(f.away_goals) AS goals_conceded
    FROM analytics.fact_match f
    WHERE f.is_finished = TRUE
      AND f.home_goals IS NOT NULL
      AND f.away_goals IS NOT NULL
    GROUP BY f.home_team_id

    UNION ALL

    SELECT
        f.away_team_id AS team_id,
        'Away' AS venue_type,
        COUNT(*) AS matches_played,
        COUNT(*) FILTER (WHERE f.home_goals = 0) AS clean_sheets,
        SUM(f.home_goals) AS goals_conceded
    FROM analytics.fact_match f
    WHERE f.is_finished = TRUE
      AND f.home_goals IS NOT NULL
      AND f.away_goals IS NOT NULL
    GROUP BY f.away_team_id
)

SELECT
    t.team_name,
    p.venue_type,
    p.matches_played,
    p.clean_sheets,
    ROUND(100.0 * p.clean_sheets / NULLIF(p.matches_played, 0), 2) AS clean_sheet_percentage,
    p.goals_conceded,
    ROUND(p.goals_conceded::numeric / NULLIF(p.matches_played, 0), 2) AS goals_conceded_per_match
FROM team_performance p
JOIN analytics.dim_team t
    ON p.team_id = t.team_id
ORDER BY
    t.team_name,
    p.venue_type;


/* ==========================================================
   ANALYSIS 17: HEAD-TO-HEAD TEAM RECORDS
   Restored to match executed output (621 pairs, min 6 matches,
   8 columns including team1_goals and team2_goals).
   Aggregated across available leagues and seasons; team1/team2
   are assigned by LEAST/GREATEST(team_id).
   Remove HAVING COUNT(*) >= 6 if you want pairs with <6 matches.
   ========================================================== */

WITH head_to_head AS (

    SELECT
        LEAST(home_team_id, away_team_id) AS team1_id,
        GREATEST(home_team_id, away_team_id) AS team2_id,
        CASE
            WHEN home_team_id < away_team_id AND home_goals > away_goals THEN 1
            WHEN away_team_id < home_team_id AND away_goals > home_goals THEN 1
            ELSE 0
        END AS team1_win,
        CASE
            WHEN home_goals = away_goals THEN 1
            ELSE 0
        END AS draw,
        CASE
            WHEN home_team_id < away_team_id AND home_goals < away_goals THEN 1
            WHEN away_team_id < home_team_id AND away_goals < home_goals THEN 1
            ELSE 0
        END AS team2_win,
        CASE
            WHEN home_team_id < away_team_id THEN home_goals
            ELSE away_goals
        END AS team1_goals,
        CASE
            WHEN home_team_id < away_team_id THEN away_goals
            ELSE home_goals
        END AS team2_goals
    FROM analytics.fact_match
    WHERE is_finished = TRUE
      AND home_goals IS NOT NULL
      AND away_goals IS NOT NULL
)

SELECT
    t1.team_name AS team1,
    t2.team_name AS team2,
    COUNT(*) AS total_matches,
    SUM(h.team1_win) AS team1_wins,
    SUM(h.draw) AS draws,
    SUM(h.team2_win) AS team2_wins,
    SUM(h.team1_goals) AS team1_goals,
    SUM(h.team2_goals) AS team2_goals
FROM head_to_head h
JOIN analytics.dim_team t1
    ON h.team1_id = t1.team_id
JOIN analytics.dim_team t2
    ON h.team2_id = t2.team_id
GROUP BY
    h.team1_id,
    h.team2_id,
    t1.team_name,
    t2.team_name
HAVING COUNT(*) >= 6
ORDER BY
    total_matches DESC,
    t1.team_name,
    t2.team_name;


/* ==========================================================
   ANALYSIS 18: CHAMPIONS AND TITLE-WINNING MARGINS
   Restored to match executed output (31 rows: bl1 2010-2025,
   bl2 2011-2025; bl2/2010 excluded because is_valid = FALSE).
   Goal differences are computed from analytics.fact_match via
   reconstructed_gd to avoid assuming an unverified GD column
   name on analytics.official_standings.
   (Check `\d analytics.official_standings` in psql if you prefer
    reading official GD directly from official_standings.)
   ========================================================== */

WITH reconstructed_gd AS (

    SELECT
        league_id,
        season_start_year,
        team_id,
        SUM(goals_for - goals_against) AS goal_difference
    FROM (
        SELECT
            league_id,
            season_start_year,
            home_team_id AS team_id,
            home_goals AS goals_for,
            away_goals AS goals_against
        FROM analytics.fact_match
        WHERE is_finished = TRUE
          AND home_goals IS NOT NULL
          AND away_goals IS NOT NULL

        UNION ALL

        SELECT
            league_id,
            season_start_year,
            away_team_id AS team_id,
            away_goals AS goals_for,
            home_goals AS goals_against
        FROM analytics.fact_match
        WHERE is_finished = TRUE
          AND home_goals IS NOT NULL
          AND away_goals IS NOT NULL
    ) tm
    GROUP BY league_id, season_start_year, team_id
),

ranked_standings AS (

    SELECT
        o.league_id,
        o.season_start_year,
        o.team_id,
        o.team_name,
        o.official_rank,
        o.points,
        gd.goal_difference AS champion_goal_diff,
        LEAD(o.team_name) OVER (
            PARTITION BY o.league_id, o.season_start_year
            ORDER BY o.official_rank
        ) AS runner_up,
        LEAD(o.points) OVER (
            PARTITION BY o.league_id, o.season_start_year
            ORDER BY o.official_rank
        ) AS runner_up_points,
        LEAD(gd.goal_difference) OVER (
            PARTITION BY o.league_id, o.season_start_year
            ORDER BY o.official_rank
        ) AS runner_up_goal_diff
    FROM analytics.official_standings o
    LEFT JOIN reconstructed_gd gd
        ON o.league_id = gd.league_id
       AND o.season_start_year = gd.season_start_year
       AND o.team_id = gd.team_id
    WHERE o.is_valid = TRUE
)

SELECT
    r.league_id,
    r.season_start_year,
    r.team_name AS champion,
    r.points AS champion_points,
    r.runner_up,
    r.runner_up_points,
    r.points - r.runner_up_points AS title_winning_margin,
    r.champion_goal_diff,
    r.runner_up_goal_diff,
    r.champion_goal_diff - r.runner_up_goal_diff AS goal_diff_margin
FROM ranked_standings r
WHERE r.official_rank = 1
ORDER BY
    r.season_start_year,
    r.league_id;


/* ==========================================================
   END OF ADVANCED SQL ANALYSIS
   TOTAL: 18 ANALYSES (20 QUERIES: 01-02, 03A, 03B, 04A, 04B, 05-18)
   ========================================================== */