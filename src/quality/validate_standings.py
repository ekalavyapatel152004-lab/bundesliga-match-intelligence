
from src.db_connection import get_connection


def run():
    connection = get_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute(
                """
                WITH team_results AS (

                    SELECT
                        league_id,
                        season_start_year,
                        home_team_id AS team_id,
                        home_goals AS gf,
                        away_goals AS ga,
                        CASE WHEN home_goals > away_goals THEN 1 ELSE 0 END AS w,
                        CASE WHEN home_goals = away_goals THEN 1 ELSE 0 END AS d,
                        CASE WHEN home_goals < away_goals THEN 1 ELSE 0 END AS l
                    FROM analytics.fact_match
                    WHERE is_finished = TRUE
                      AND home_goals IS NOT NULL
                      AND away_goals IS NOT NULL

                    UNION ALL

                    SELECT
                        league_id,
                        season_start_year,
                        away_team_id,
                        away_goals,
                        home_goals,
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
                        SUM(w) AS wins,
                        SUM(d) AS draws,
                        SUM(l) AS losses,
                        SUM(gf) AS goals_for,
                        SUM(ga) AS goals_against,
                        SUM(gf - ga) AS goal_difference,
                        SUM(w * 3 + d) AS points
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

                INSERT INTO analytics.table_validation (
                    league_id,
                    season_start_year,
                    team_id,
                    reconstructed_rank,
                    official_rank,
                    reconstructed_points,
                    official_points,
                    computed_points,
                    points_diff,
                    points_match,
                    rank_match,
                    checked_at
                )
                SELECT
                    o.league_id,
                    o.season_start_year,
                    o.team_id,
                    r.reconstructed_rank,
                    o.official_rank,
                    r.points,
                    o.points,
                    r.points,
                    r.points - o.points,
                    (r.points = o.points),
                    (r.reconstructed_rank = o.official_rank),
                    NOW()
                FROM analytics.official_standings o
                JOIN ranked r
                  ON r.league_id = o.league_id
                 AND r.season_start_year = o.season_start_year
                 AND r.team_id = o.team_id
                 WHERE o.is_valid = TRUE
                ON CONFLICT DO NOTHING
                """
            )

            inserted = cursor.rowcount
            connection.commit()

            print("Validation records inserted:", inserted)

            cursor.execute(
                """
                SELECT
                    COUNT(*) AS teams_compared,
                    COUNT(*) FILTER (
                        WHERE points_match = TRUE
                    ) AS points_matched,
                    COUNT(*) FILTER (
                        WHERE rank_match = TRUE
                    ) AS ranks_matched,
                    COUNT(*) FILTER (
                        WHERE points_match = FALSE
                    ) AS points_differ
                FROM analytics.table_validation
                """
            )

            result = cursor.fetchone()

            print("\nVALIDATION SUMMARY")
            print("Teams compared:", result[0])
            print("Points matched:", result[1])
            print("Ranks matched:", result[2])
            print("Points differ:", result[3])

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    run()
