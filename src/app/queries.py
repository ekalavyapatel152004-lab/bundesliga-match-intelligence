LEAGUE_OPTIONS = {
    "Bundesliga": "bl1",
    "2. Bundesliga": "bl2",
}
SEASON_OPTIONS = list(range(2010, 2026))

HOME_KPIS = """
SELECT
    COUNT(*)::int AS matches,
    COALESCE(SUM(home_goals + away_goals), 0)::int AS goals,
    ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals > away_goals)
          / NULLIF(COUNT(*), 0), 1) AS home_win_pct,
    ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals = away_goals)
          / NULLIF(COUNT(*), 0), 1) AS draw_pct
FROM analytics.fact_match m
JOIN analytics.dim_league l ON l.league_id = m.league_id
WHERE l.league_shortcut = %s
  AND m.season_start_year = %s
  AND m.is_finished = TRUE
  AND m.home_goals IS NOT NULL
  AND m.away_goals IS NOT NULL;
"""

SEASON_SUMMARY = """
WITH team_results AS (
    SELECT home_team_id AS team_id,
           COUNT(*) AS played,
           COUNT(*) FILTER (WHERE home_goals > away_goals) AS wins,
           COUNT(*) FILTER (WHERE home_goals = away_goals) AS draws,
           COUNT(*) FILTER (WHERE home_goals < away_goals) AS losses,
           SUM(home_goals)::int AS gf,
           SUM(away_goals)::int AS ga
    FROM analytics.fact_match m
    JOIN analytics.dim_league l ON l.league_id = m.league_id
    WHERE l.league_shortcut = %s AND m.season_start_year = %s
      AND m.is_finished = TRUE
    GROUP BY home_team_id

    UNION ALL

    SELECT away_team_id AS team_id,
           COUNT(*) AS played,
           COUNT(*) FILTER (WHERE away_goals > home_goals) AS wins,
           COUNT(*) FILTER (WHERE away_goals = home_goals) AS draws,
           COUNT(*) FILTER (WHERE away_goals < home_goals) AS losses,
           SUM(away_goals)::int AS gf,
           SUM(home_goals)::int AS ga
    FROM analytics.fact_match m
    JOIN analytics.dim_league l ON l.league_id = m.league_id
    WHERE l.league_shortcut = %s AND m.season_start_year = %s
      AND m.is_finished = TRUE
    GROUP BY away_team_id
),
combined AS (
    SELECT team_id, SUM(played)::int AS played,
           SUM(wins)::int AS wins, SUM(draws)::int AS draws,
           SUM(losses)::int AS losses, SUM(gf)::int AS goals_for,
           SUM(ga)::int AS goals_against,
           (SUM(gf) - SUM(ga))::int AS goal_difference,
           (SUM(wins) * 3 + SUM(draws))::int AS points
    FROM team_results GROUP BY team_id
)
SELECT ROW_NUMBER() OVER (
           ORDER BY points DESC, goal_difference DESC, goals_for DESC
       ) AS rank,
       t.team_name, c.played, c.wins, c.draws, c.losses,
       c.goals_for, c.goals_against, c.goal_difference, c.points
FROM combined c
JOIN analytics.dim_team t ON t.team_id = c.team_id
ORDER BY rank, t.team_name;
"""

TEAM_OPTIONS = """
SELECT DISTINCT t.team_id, t.team_name
FROM analytics.fact_match m
JOIN analytics.dim_league l ON l.league_id = m.league_id
JOIN analytics.dim_team t
  ON t.team_id = m.home_team_id OR t.team_id = m.away_team_id
WHERE l.league_shortcut = %s AND m.season_start_year = %s
ORDER BY t.team_name;
"""

TEAM_MATCHES = """
SELECT m.match_datetime, m.matchday,
       ht.team_name AS home_team, at.team_name AS away_team,
       m.home_goals, m.away_goals
FROM analytics.fact_match m
JOIN analytics.dim_league l ON l.league_id = m.league_id
JOIN analytics.dim_team ht ON ht.team_id = m.home_team_id
JOIN analytics.dim_team at ON at.team_id = m.away_team_id
WHERE l.league_shortcut = %s AND m.season_start_year = %s
  AND m.is_finished = TRUE
  AND (m.home_team_id = %s OR m.away_team_id = %s)
ORDER BY m.match_datetime;
"""

MATCH_LIST = """
SELECT m.match_datetime, m.matchday,
       ht.team_name AS home_team, at.team_name AS away_team,
       m.home_goals, m.away_goals, v.venue_name
FROM analytics.fact_match m
JOIN analytics.dim_league l ON l.league_id = m.league_id
JOIN analytics.dim_team ht ON ht.team_id = m.home_team_id
JOIN analytics.dim_team at ON at.team_id = m.away_team_id
LEFT JOIN analytics.dim_venue v ON v.venue_id = m.venue_id
WHERE l.league_shortcut = %s AND m.season_start_year = %s
  AND m.is_finished = TRUE
ORDER BY m.match_datetime DESC;
"""

PLAYER_SCORERS = """
SELECT
    COALESCE(NULLIF(TRIM(g.player_name), ''), 'Unknown player') AS player,
    COUNT(*)::int AS goals,
    COUNT(*) FILTER (WHERE COALESCE(g.is_penalty, FALSE))::int AS penalties,
    COUNT(*) FILTER (WHERE COALESCE(g.is_own_goal, FALSE))::int AS own_goals
FROM analytics.fact_goal g
JOIN analytics.fact_match m ON m.match_id = g.match_id
JOIN analytics.dim_league l ON l.league_id = m.league_id
WHERE l.league_shortcut = %s AND m.season_start_year = %s
GROUP BY COALESCE(NULLIF(TRIM(g.player_name), ''), 'Unknown player')
ORDER BY goals DESC, player
LIMIT 30;
"""

ELO_TEAMS = """
SELECT DISTINCT t.team_id, t.team_name
FROM analytics.elo_rating e
JOIN analytics.dim_team t ON t.team_id = e.team_id
JOIN analytics.fact_match m ON m.match_id = e.match_id
JOIN analytics.dim_league l ON l.league_id = m.league_id
WHERE l.league_shortcut = %s
ORDER BY t.team_name;
"""

ELO_HISTORY = """
SELECT m.match_datetime, e.rating_after, t.team_name
FROM analytics.elo_rating e
JOIN analytics.fact_match m ON m.match_id = e.match_id
JOIN analytics.dim_team t ON t.team_id = e.team_id
JOIN analytics.dim_league l ON l.league_id = m.league_id
WHERE l.league_shortcut = %s AND t.team_id = %s
ORDER BY m.match_datetime, m.match_id;
"""

SIMULATION_RESULTS = """
SELECT t.team_name,
       s.title_probability,
       s.top_four_probability,
       s.relegation_probability,
       s.expected_points,
       s.simulations_run,
       s.as_of_matchday
FROM analytics.sim_results s
JOIN analytics.dim_league l ON l.league_id = s.league_id
JOIN analytics.dim_team t ON t.team_id = s.team_id
WHERE l.league_shortcut = %s
  AND s.season_start_year = %s
  AND s.as_of_matchday = (
      SELECT MAX(s2.as_of_matchday)
      FROM analytics.sim_results s2
      WHERE s2.league_id = s.league_id
        AND s2.season_start_year = s.season_start_year
  )
ORDER BY s.title_probability DESC, s.expected_points DESC;
"""
