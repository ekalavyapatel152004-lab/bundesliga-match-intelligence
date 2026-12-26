from psycopg.types.json import Jsonb
from src.db_connection import get_connection

RULES = [
    ("match_id_unique", "fact_match", "Duplicate match IDs", "SELECT COUNT(*) FROM (SELECT match_id FROM analytics.fact_match GROUP BY match_id HAVING COUNT(*) > 1) x"),
    ("match_datetime_present", "fact_match", "Matches missing date/time", "SELECT COUNT(*) FROM analytics.fact_match WHERE match_datetime IS NULL"),
    ("home_team_present", "fact_match", "Matches missing home team", "SELECT COUNT(*) FROM analytics.fact_match WHERE home_team_id IS NULL"),
    ("away_team_present", "fact_match", "Matches missing away team", "SELECT COUNT(*) FROM analytics.fact_match WHERE away_team_id IS NULL"),
    ("different_teams", "fact_match", "Matches with same home and away team", "SELECT COUNT(*) FROM analytics.fact_match WHERE home_team_id = away_team_id"),
    ("nonnegative_home_goals", "fact_match", "Negative home goals", "SELECT COUNT(*) FROM analytics.fact_match WHERE home_goals < 0"),
    ("nonnegative_away_goals", "fact_match", "Negative away goals", "SELECT COUNT(*) FROM analytics.fact_match WHERE away_goals < 0"),
    ("valid_league", "fact_match", "Matches without valid league", "SELECT COUNT(*) FROM analytics.fact_match m LEFT JOIN analytics.dim_league l USING (league_id) WHERE l.league_id IS NULL"),
    ("valid_home_team_fk", "fact_match", "Invalid home team references", "SELECT COUNT(*) FROM analytics.fact_match m LEFT JOIN analytics.dim_team t ON m.home_team_id=t.team_id WHERE m.home_team_id IS NOT NULL AND t.team_id IS NULL"),
    ("valid_away_team_fk", "fact_match", "Invalid away team references", "SELECT COUNT(*) FROM analytics.fact_match m LEFT JOIN analytics.dim_team t ON m.away_team_id=t.team_id WHERE m.away_team_id IS NOT NULL AND t.team_id IS NULL"),
    ("finished_match_has_score", "fact_match", "Finished matches missing score", "SELECT COUNT(*) FROM analytics.fact_match WHERE is_finished AND (home_goals IS NULL OR away_goals IS NULL)"),
    ("goal_match_fk", "fact_goal", "Goals without matching match", "SELECT COUNT(*) FROM analytics.fact_goal g LEFT JOIN analytics.fact_match m USING (match_id) WHERE m.match_id IS NULL"),
    ("goal_minute_nonnegative", "fact_goal", "Goals with negative minute", "SELECT COUNT(*) FROM analytics.fact_goal WHERE minute < 0"),
    ("goal_score_nonnegative", "fact_goal", "Goals with negative score", "SELECT COUNT(*) FROM analytics.fact_goal WHERE score_home < 0 OR score_away < 0"),
]

def run_quality_checks(etl_run_id=None):
    conn = get_connection()
    try:
        with conn:
            with conn.cursor() as cur:
                results = []
                for rule_name, table_name, description, query in RULES:
                    cur.execute(query)
                    failed = int(cur.fetchone()[0])
                    cur.execute(f"SELECT COUNT(*) FROM analytics.{table_name}")
                    total = int(cur.fetchone()[0])
                    passed = failed == 0
                    details = {"description": description, "status": "PASS" if passed else "FAIL"}
                    cur.execute("""
                        INSERT INTO analytics.dq_results
                        (etl_run_id, rule_name, table_name, failed_rows, total_rows, passed, details)
                        VALUES (%s,%s,%s,%s,%s,%s,%s)
                    """, (etl_run_id, rule_name, table_name, failed, total, passed, Jsonb(details)))
                    results.append((rule_name, failed, total, passed))
        for row in results:
            print(f"{row[0]}: failed={row[1]}, total={row[2]}, passed={row[3]}")
        print(f"Completed {len(results)} data quality checks.")
    finally:
        conn.close()

if __name__ == "__main__":
    run_quality_checks()
