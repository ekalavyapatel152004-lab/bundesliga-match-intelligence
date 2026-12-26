import json
from psycopg.types.json import Jsonb
from src.db_connection import get_connection
from src.transform.transform_matches import transform_all

def _resolve_team(cur, team):
    source_id = team["source_team_id"]
    name = team["team_name"]
    short = team.get("short_name")

    cur.execute("SELECT team_id FROM analytics.dim_team WHERE source_team_id = %s", (source_id,))
    row = cur.fetchone()
    if row:
        team_id = row[0]
        cur.execute(
            "UPDATE analytics.dim_team SET short_name = COALESCE(%s, short_name) WHERE team_id = %s",
            (short, team_id),
        )
        return team_id

    cur.execute("SELECT team_id FROM analytics.dim_team WHERE team_name = %s", (name,))
    row = cur.fetchone()
    if row:
        team_id = row[0]
        # Multiple historical source IDs can represent the same named team.
        # Reuse the canonical team row; preserve its existing unique source ID.
        cur.execute(
            "UPDATE analytics.dim_team SET short_name = COALESCE(%s, short_name) WHERE team_id = %s",
            (short, team_id),
        )
        return team_id

    cur.execute(
        """INSERT INTO analytics.dim_team (source_team_id, team_name, short_name)
           VALUES (%s, %s, %s) RETURNING team_id""",
        (source_id, name, short),
    )
    return cur.fetchone()[0]

def _resolve_venue(cur, venue):
    source_id = venue["source_venue_id"]
    name = venue["venue_name"]
    city = venue.get("city")

    cur.execute("SELECT venue_id FROM analytics.dim_venue WHERE source_venue_id = %s", (source_id,))
    row = cur.fetchone()
    if row:
        return row[0]

    cur.execute(
        """SELECT venue_id FROM analytics.dim_venue
           WHERE venue_name = %s AND city IS NOT DISTINCT FROM %s""",
        (name, city),
    )
    row = cur.fetchone()
    if row:
        return row[0]

    cur.execute(
        """INSERT INTO analytics.dim_venue (source_venue_id, venue_name, city)
           VALUES (%s, %s, %s) RETURNING venue_id""",
        (source_id, name, city),
    )
    return cur.fetchone()[0]

def run_load():
    matches, teams, venues, goals, rejected = transform_all()
    conn = get_connection()
    try:
        # The connection context commits on success and rolls back on failure.
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO analytics.etl_run_log
                       (pipeline_name, run_status, rows_read)
                       VALUES ('bundesliga_full_etl', 'RUNNING', %s)
                       RETURNING etl_run_id""",
                    (len(matches) + len(rejected),),
                )
                etl_run_id = cur.fetchone()[0]

                for shortcut, name in (("bl1", "Bundesliga"), ("bl2", "2. Bundesliga")):
                    cur.execute(
                        """INSERT INTO analytics.dim_league (league_shortcut, league_name)
                           VALUES (%s, %s)
                           ON CONFLICT (league_shortcut)
                           DO UPDATE SET league_name = EXCLUDED.league_name""",
                        (shortcut, name),
                    )

                cur.execute("SELECT league_id, league_shortcut FROM analytics.dim_league")
                league_ids = {shortcut: league_id for league_id, shortcut in cur.fetchall()}

                team_ids = {}
                for team in teams:
                    team_ids[team["source_team_id"]] = _resolve_team(cur, team)

                venue_ids = {}
                for venue in venues:
                    venue_ids[venue["source_venue_id"]] = _resolve_venue(cur, venue)

                for m in matches:
                    league_id = league_ids.get(m["league_shortcut"])
                    if league_id is None:
                        raise RuntimeError(f"Missing league dimension: {m['league_shortcut']}")
                    cur.execute(
                        """INSERT INTO analytics.fact_match (
                               match_id, league_id, season_start_year, matchday,
                               match_datetime, home_team_id, away_team_id, venue_id,
                               home_goals, away_goals, is_finished, attendance, source_payload
                           ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                           ON CONFLICT (match_id) DO UPDATE SET
                               league_id = EXCLUDED.league_id,
                               season_start_year = EXCLUDED.season_start_year,
                               matchday = EXCLUDED.matchday,
                               match_datetime = EXCLUDED.match_datetime,
                               home_team_id = EXCLUDED.home_team_id,
                               away_team_id = EXCLUDED.away_team_id,
                               venue_id = EXCLUDED.venue_id,
                               home_goals = EXCLUDED.home_goals,
                               away_goals = EXCLUDED.away_goals,
                               is_finished = EXCLUDED.is_finished,
                               attendance = EXCLUDED.attendance,
                               source_payload = EXCLUDED.source_payload,
                               loaded_at = NOW()""",
                        (
                            m["match_id"], league_id, m["season_start_year"], m["matchday"],
                            m["match_datetime"], team_ids[m["home_source_team_id"]],
                            team_ids[m["away_source_team_id"]], venue_ids.get(m["venue_source_id"]),
                            m["home_goals"], m["away_goals"], m["is_finished"],
                            m["attendance"], Jsonb(json.loads(m["source_payload"])),
                        ),
                    )

                # Replace goals for imported matches so reruns remain idempotent.
                match_ids = [m["match_id"] for m in matches]
                if match_ids:
                    cur.execute("DELETE FROM analytics.fact_goal WHERE match_id = ANY(%s)", (match_ids,))

                for g in goals:
                    cur.execute(
                        """INSERT INTO analytics.fact_goal (
                               match_id, team_id, player_name, minute, score_home,
                               score_away, is_penalty, is_own_goal, source_payload
                           ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (
                            g["match_id"], team_ids.get(g["scoring_source_team_id"]),
                            g["player_name"], g["minute"], g["score_home"], g["score_away"],
                            g["is_penalty"], g["is_own_goal"],
                            Jsonb(json.loads(g["source_payload"])),
                        ),
                    )

                rejected_json = json.dumps(rejected, ensure_ascii=False)[:20000] if rejected else None
                cur.execute(
                    """UPDATE analytics.etl_run_log
                       SET finished_at = NOW(), run_status = 'SUCCESS',
                           rows_inserted = %s, rows_updated = 0, error_message = %s
                       WHERE etl_run_id = %s""",
                    (len(matches) + len(goals), rejected_json, etl_run_id),
                )

        print(f"ETL run ID: {etl_run_id}")
        print(f"Matches processed: {len(matches)}")
        print(f"Source teams processed: {len(teams)}")
        print(f"Venues processed: {len(venues)}")
        print(f"Goals loaded: {len(goals)}")
        print(f"Matches flagged for review: {len(rejected)}")
        print("ETL load completed successfully.")
        return etl_run_id
    finally:
        conn.close()

if __name__ == "__main__":
    run_load()
