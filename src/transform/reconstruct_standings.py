
from src.db_connection import get_connection


SQL = """
WITH team_results AS (

    SELECT
        league_id,
        season_start_year,
        home_team_id AS team_id,
        home_goals AS goals_for,
        away_goals AS goals_against,
        CASE WHEN home_goals > away_goals THEN 1 ELSE 0 END AS won,
        CASE WHEN home_goals = away_goals THEN 1 ELSE 0 END AS drawn,
        CASE WHEN home_goals < away_goals THEN 1 ELSE 0 END AS lost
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
        home_goals AS goals_against,
        CASE WHEN away_goals > home_goals THEN 1 ELSE 0 END,
        CASE WHEN away_goals = home_goals THEN 1 ELSE 0 END,
        CASE WHEN away_goals < home_goals THEN 1 ELSE 0 END
    FROM analytics.fact_match
    WHERE is_finished = TRUE
      AND home_goals IS NOT NULL
      AND away_goals IS NOT NULL
),

aggregated AS (
    SELECT
        league_id,
        season_start_year,
        team_id,
        COUNT(*) AS matches_played,
        SUM(won) AS wins,
        SUM(drawn) AS draws,
        SUM(lost) AS losses,
        SUM(goals_for) AS goals_for,
        SUM(goals_against) AS goals_against,
        SUM(goals_for - goals_against) AS goal_difference,
        SUM(won * 3 + drawn) AS points
    FROM team_results
    GROUP BY league_id, season_start_year, team_id
),

ranked AS (
    SELECT
        *,
        RANK() OVER (
            PARTITION BY league_id, season_start_year
            ORDER BY
                points DESC,
                goal_difference DESC,
                goals_for DESC
        ) AS reconstructed_rank
    FROM aggregated
)

SELECT
    league_id,
    season_start_year,
    team_id,
    reconstructed_rank,
    matches_played,
    wins,
    draws,
    losses,
    goals_for,
    goals_against,
    goal_difference,
    points
FROM ranked
ORDER BY league_id, season_start_year, reconstructed_rank;
"""


def run():
    connection = get_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(SQL)
            rows = cursor.fetchall()

        print("Reconstructed team-season records:", len(rows))

        return rows

    finally:
        connection.close()


if __name__ == "__main__":
    run()
