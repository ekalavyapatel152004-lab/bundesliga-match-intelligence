
import json
from pathlib import Path

from src.db_connection import get_connection

DATA_DIR = Path("data/raw/official_tables")


def load_file(connection, file_path):
    parts = file_path.stem.split("_")
    league_shortcut = parts[0]
    season = int(parts[1])

    with file_path.open("r", encoding="utf-8") as file:
        records = json.load(file)

    with connection.cursor() as cursor:

        cursor.execute(
            """
            SELECT league_id
            FROM analytics.dim_league
            WHERE league_shortcut = %s
            """,
            (league_shortcut,)
        )

        league_row = cursor.fetchone()

        if not league_row:
            raise ValueError(
                f"League not found: {league_shortcut}"
            )

        league_id = league_row[0]

        for rank, record in enumerate(records, start=1):

            source_team_id = (
                record.get("teamId")
                or record.get("teamInfoId")
            )

            team_name = record["teamName"]

            cursor.execute(
                """
                SELECT team_id
                FROM analytics.dim_team
                WHERE source_team_id = %s
                   OR team_name = %s
                ORDER BY
                    CASE
                        WHEN source_team_id = %s THEN 0
                        ELSE 1
                    END
                LIMIT 1
                """,
                (source_team_id, team_name, source_team_id)
            )

            team_row = cursor.fetchone()

            if not team_row:
                raise ValueError(
                    f"Team not found in dim_team: {team_name}"
                )

            team_id = team_row[0]

            cursor.execute(
                """
                INSERT INTO analytics.official_standings (
                    league_id,
                    season_start_year,
                    team_id,
                    team_name,
                    official_rank,
                    matches_played,
                    wins,
                    draws,
                    losses,
                    goals_for,
                    goals_against,
                    goal_difference,
                    points,
                    source_payload
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s
                )
                ON CONFLICT (
                    league_id,
                    season_start_year,
                    team_id
                )
                DO UPDATE SET
                    team_name = EXCLUDED.team_name,
                    official_rank = EXCLUDED.official_rank,
                    matches_played = EXCLUDED.matches_played,
                    wins = EXCLUDED.wins,
                    draws = EXCLUDED.draws,
                    losses = EXCLUDED.losses,
                    goals_for = EXCLUDED.goals_for,
                    goals_against = EXCLUDED.goals_against,
                    goal_difference = EXCLUDED.goal_difference,
                    points = EXCLUDED.points,
                    source_payload = EXCLUDED.source_payload,
                    loaded_at = NOW()
                """,
                (
                    league_id,
                    season,
                    team_id,
                    team_name,
                    rank,
                    record["matches"],
                    record["won"],
                    record["draw"],
                    record["lost"],
                    record["goals"],
                    record["opponentGoals"],
                    record["goalDiff"],
                    record["points"],
                    json.dumps(record, ensure_ascii=False)
                )
            )


def run():
    if not DATA_DIR.exists():
        raise FileNotFoundError(
            "Official tables directory not found. Run extraction first."
        )

    files = sorted(DATA_DIR.glob("*.json"))

    if not files:
        raise FileNotFoundError("No official standings JSON files found.")

    connection = get_connection()

    try:
        for file_path in files:
            try:
                load_file(connection, file_path)
                connection.commit()
                print("Loaded:", file_path.name)

            except Exception:
                connection.rollback()
                raise

        print("\nOfficial standings loading completed.")
        print("Files processed:", len(files))

    finally:
        connection.close()


if __name__ == "__main__":
    run()
