"""
Bundesliga Match Intelligence
Elo Rating Model

Calculates chronological Elo ratings independently
for Bundesliga and 2. Bundesliga.

Database:
    PostgreSQL
    Schema: analytics

Output:
    analytics.elo_rating

Model settings:
    Initial rating = 1500.0
    Home advantage = 60.0
    K-factor = 20.0

Each completed match creates two records:
1. Home team
2. Away team

Ratings are recorded before being updated with
the result of the current match.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any

import psycopg


# ---------------------------------------------------------
# PROJECT SETTINGS
# ---------------------------------------------------------

INITIAL_RATING = 1500.0
HOME_ADVANTAGE = 60.0
K_FACTOR = 20.0
EXPECTED_MATCH_COUNT = 9792

SCHEMA = "analytics"

PROJECT_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------
# LOAD ENVIRONMENT VARIABLES
# ---------------------------------------------------------

def load_project_env() -> None:
    """
    Load basic KEY=VALUE settings from the project's .env file.
    Existing operating-system environment variables take priority.
    """
    env_file = PROJECT_ROOT / ".env"

    if not env_file.exists():
        return

    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")

        if key:
            os.environ.setdefault(key, value)


def get_database_connection() -> psycopg.Connection:
    """
    Connect to the project's PostgreSQL database.

    Uses autocommit=True so read queries do not leave an implicit
    transaction open, allowing conn.transaction() in save_elo_records()
    to start and commit a clean top-level transaction.

    Supports DATABASE_URL or standard PG environment variables.
    """
    load_project_env()

    database_url = os.getenv("DATABASE_URL")

    if database_url:
        return psycopg.connect(
            database_url,
            autocommit=True,
        )

    return psycopg.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        dbname=os.getenv("PGDATABASE", "bundesliga_intelligence"),
        user=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD") or None,
        connect_timeout=10,
        autocommit=True,
    )


# ---------------------------------------------------------
# ELO FORMULAS
# ---------------------------------------------------------

def expected_home_score(
    home_rating: float,
    away_rating: float,
) -> float:
    """
    Calculate the expected home-team result.

    Home advantage is added to the home rating.
    """
    rating_difference = away_rating - (home_rating + HOME_ADVANTAGE)
    return 1.0 / (1.0 + math.pow(10.0, rating_difference / 400.0))


def actual_home_score(
    home_goals: int,
    away_goals: int,
) -> float:
    """
    Convert the actual match result into an Elo score.

    Home win = 1.0
    Draw     = 0.5
    Away win = 0.0
    """
    if home_goals > away_goals:
        return 1.0

    if home_goals == away_goals:
        return 0.5

    return 0.0


def calculate_new_ratings(
    home_rating: float,
    away_rating: float,
    home_goals: int,
    away_goals: int,
    k_factor: float = K_FACTOR,
) -> tuple[float, float]:
    """
    Calculate new ratings after a completed match.

    Both teams' ratings are updated symmetrically.
    """
    expected_home = expected_home_score(home_rating, away_rating)
    expected_away = 1.0 - expected_home

    actual_home = actual_home_score(home_goals, away_goals)
    actual_away = 1.0 - actual_home

    new_home_rating = home_rating + k_factor * (actual_home - expected_home)
    new_away_rating = away_rating + k_factor * (actual_away - expected_away)

    return (
        round(new_home_rating, 4),
        round(new_away_rating, 4),
    )


# ---------------------------------------------------------
# FETCH MATCH DATA
# ---------------------------------------------------------

def fetch_matches(
    conn: psycopg.Connection,
) -> list[tuple[Any, ...]]:
    """
    Fetch all usable completed matches.

    Matches are ordered chronologically within each league.
    Match ID provides a deterministic tie-breaker.
    """
    query = f"""
        SELECT
            f.match_id,
            f.league_id,
            l.league_shortcut,
            f.season_start_year,
            f.match_datetime,
            f.home_team_id,
            f.away_team_id,
            f.home_goals,
            f.away_goals
        FROM {SCHEMA}.fact_match f
        JOIN {SCHEMA}.dim_league l
            ON f.league_id = l.league_id
        WHERE f.is_finished = TRUE
          AND f.match_datetime IS NOT NULL
          AND f.home_team_id IS NOT NULL
          AND f.away_team_id IS NOT NULL
          AND f.home_team_id <> f.away_team_id
          AND f.home_goals IS NOT NULL
          AND f.away_goals IS NOT NULL
          AND f.home_goals >= 0
          AND f.away_goals >= 0
        ORDER BY
            f.league_id,
            f.match_datetime,
            f.match_id;
    """

    return conn.execute(query).fetchall()


# ---------------------------------------------------------
# CALCULATE ALL ELO RATINGS
# ---------------------------------------------------------

def calculate_elo_records(
    matches: list[tuple[Any, ...]],
) -> list[tuple[Any, ...]]:
    """
    Process matches chronologically.

    Each league maintains its own team-rating history.

    Returns:
        List of records ready for PostgreSQL insertion.
    """
    ratings: dict[tuple[int, int], float] = {}
    elo_records: list[tuple[Any, ...]] = []
    matches_processed = 0

    for match in matches:
        (
            match_id,
            league_id,
            league_shortcut,
            season_start_year,
            match_datetime,
            home_team_id,
            away_team_id,
            home_goals,
            away_goals,
        ) = match

        # Each team has a separate rating within each league.
        home_key = (league_id, home_team_id)
        away_key = (league_id, away_team_id)

        # Initialize ratings when a team first appears.
        home_before = ratings.get(home_key, INITIAL_RATING)
        away_before = ratings.get(away_key, INITIAL_RATING)

        # Calculate new ratings only after capturing pre-match ratings.
        home_after, away_after = calculate_new_ratings(
            home_rating=home_before,
            away_rating=away_before,
            home_goals=int(home_goals),
            away_goals=int(away_goals),
            k_factor=K_FACTOR,
        )

        # Store the home-team record.
        elo_records.append(
            (
                match_id,
                home_team_id,
                home_before,
                home_after,
                match_datetime,
                K_FACTOR,
            )
        )

        # Store the away-team record.
        elo_records.append(
            (
                match_id,
                away_team_id,
                away_before,
                away_after,
                match_datetime,
                K_FACTOR,
            )
        )

        # Update ratings for subsequent matches.
        ratings[home_key] = home_after
        ratings[away_key] = away_after

        matches_processed += 1

        if matches_processed % 1000 == 0:
            print(f"Processed {matches_processed:,} matches...")

    print(f"\nTotal matches processed: {matches_processed:,}")
    print(f"Total Elo records calculated: {len(elo_records):,}")
    print(f"Teams with separate league ratings: {len(ratings):,}")

    return elo_records


# ---------------------------------------------------------
# SAVE ELO RATINGS TO POSTGRESQL
# ---------------------------------------------------------

def save_elo_records(
    conn: psycopg.Connection,
    elo_records: list[tuple[Any, ...]],
) -> None:
    """
    Replace existing Elo records with the newly calculated dataset.

    The DELETE and INSERT execute inside a single transaction.
    If insertion fails, PostgreSQL rolls back the deletion.
    """
    insert_query = f"""
        INSERT INTO {SCHEMA}.elo_rating (
            match_id,
            team_id,
            rating_before,
            rating_after,
            calculated_at,
            k_factor
        )
        VALUES (%s, %s, %s, %s, %s, %s);
    """

    print("\nSaving Elo records to PostgreSQL...")

    with conn.transaction():
        # Delete only the Elo model's previous results.
        # No match, goal, ETL, or standings tables are touched.
        conn.execute(f"DELETE FROM {SCHEMA}.elo_rating;")

        with conn.cursor() as cursor:
            cursor.executemany(insert_query, elo_records)

    print("Elo records saved successfully.")


# ---------------------------------------------------------
# VERIFY DATABASE RESULTS
# ---------------------------------------------------------

def verify_elo_results(
    conn: psycopg.Connection,
    expected_matches: int = EXPECTED_MATCH_COUNT,
) -> None:
    """
    Print per-league summary stats and verify row counts.
    Casts rating aggregates to ::numeric so ROUND works for both
    NUMERIC and DOUBLE PRECISION PostgreSQL columns.
    """
    query = f"""
        SELECT
            l.league_shortcut,
            COUNT(*) AS elo_records,
            COUNT(DISTINCT e.match_id) AS matches,
            COUNT(DISTINCT e.team_id) AS teams,
            ROUND(AVG(e.rating_after)::numeric, 2) AS average_rating,
            ROUND(MIN(e.rating_after)::numeric, 2) AS minimum_rating,
            ROUND(MAX(e.rating_after)::numeric, 2) AS maximum_rating
        FROM {SCHEMA}.elo_rating e
        JOIN {SCHEMA}.fact_match f
            ON e.match_id = f.match_id
        JOIN {SCHEMA}.dim_league l
            ON f.league_id = l.league_id
        GROUP BY l.league_shortcut
        ORDER BY l.league_shortcut;
    """

    results = conn.execute(query).fetchall()

    print("\n========== ELO DATABASE VERIFICATION ==========")

    for row in results:
        (
            league,
            records,
            matches,
            teams,
            average_rating,
            minimum_rating,
            maximum_rating,
        ) = row

        print(f"\nLeague: {league}")
        print(f"Elo records: {records:,}")
        print(f"Matches: {matches:,}")
        print(f"Teams: {teams:,}")
        print(f"Average rating: {average_rating}")
        print(f"Minimum rating: {minimum_rating}")
        print(f"Maximum rating: {maximum_rating}")

    total_row = conn.execute(
        f"SELECT COUNT(*) FROM {SCHEMA}.elo_rating;"
    ).fetchone()
    total_records = total_row[0] if total_row is not None else 0

    print(f"\nTotal Elo records: {total_records:,}")

    expected_records = 2 * expected_matches
    if total_records != expected_records:
        raise RuntimeError(
            f"Unexpected Elo record count: found {total_records:,}, "
            f"expected {expected_records:,}."
        )

    print("\nELO MODEL VERIFICATION PASSED.")


# ---------------------------------------------------------
# MAIN EXECUTION
# ---------------------------------------------------------

def run() -> None:
    print("============================================")
    print(" BUNDESLIGA MATCH INTELLIGENCE")
    print(" ELO RATING MODEL")
    print("============================================")

    print("\nModel configuration:")
    print("Initial rating:", INITIAL_RATING)
    print("Home advantage:", HOME_ADVANTAGE)
    print("K-factor:", K_FACTOR)

    conn = None

    try:
        print("\nConnecting to PostgreSQL...")
        conn = get_database_connection()
        print("Database connection successful.")

        print("\nFetching completed matches...")
        matches = fetch_matches(conn)

        if not matches:
            raise RuntimeError("No usable completed matches found.")

        print(f"Usable matches fetched: {len(matches):,}")

        if len(matches) != EXPECTED_MATCH_COUNT:
            raise RuntimeError(
                f"Expected {EXPECTED_MATCH_COUNT:,} usable matches, "
                f"but found {len(matches):,}. "
                "Check the source data before rebuilding Elo."
            )

        print("\nCalculating Elo ratings...")
        elo_records = calculate_elo_records(matches)

        if len(elo_records) != len(matches) * 2:
            raise RuntimeError(
                "Each match must produce exactly two Elo records."
            )

        print("\nWriting results to database...")
        save_elo_records(conn, elo_records)
        verify_elo_results(conn, expected_matches=len(matches))

        print("\n============================================")
        print(" ELO MODEL COMPLETED SUCCESSFULLY")
        print("============================================")

    except Exception:
        print("\nELO MODEL FAILED.")
        raise

    finally:
        if conn is not None:
            conn.close()
            print("\nDatabase connection closed.")


if __name__ == "__main__":
    run()