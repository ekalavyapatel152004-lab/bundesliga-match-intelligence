
from collections import defaultdict

import numpy as np

from src.models.elo_model import (
    get_database_connection,
    load_project_env,
)


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

N_SIMULATIONS = 10_000
AS_OF_MATCHDAY = 10
RANDOM_SEED = 42

# Prior matches used to stabilize early-season team strengths.
PRIOR_GAMES = 5


# ---------------------------------------------------------
# LOAD MATCH DATA
# ---------------------------------------------------------

def fetch_matches(conn):
    query = """
        SELECT
            m.league_id,
            l.league_shortcut,
            m.season_start_year,
            m.matchday,
            m.home_team_id,
            m.away_team_id,
            m.home_goals,
            m.away_goals
        FROM analytics.fact_match m
        JOIN analytics.dim_league l
            ON m.league_id = l.league_id
        WHERE m.is_finished = TRUE
          AND m.home_goals IS NOT NULL
          AND m.away_goals IS NOT NULL
          AND m.matchday IS NOT NULL
        ORDER BY
            l.league_shortcut,
            m.season_start_year,
            m.matchday,
            m.match_datetime;
    """

    with conn.cursor() as cur:
        cur.execute(query)
        return cur.fetchall()


# ---------------------------------------------------------
# CALCULATE TEAM STRENGTHS
# ---------------------------------------------------------

def calculate_team_strengths(training_matches, team_ids):
    n = len(team_ids)
    team_index = {team_id: i for i, team_id in enumerate(team_ids)}

    home_scored = np.zeros(n)
    home_conceded = np.zeros(n)
    home_games = np.zeros(n)

    away_scored = np.zeros(n)
    away_conceded = np.zeros(n)
    away_games = np.zeros(n)

    total_home_goals = 0
    total_away_goals = 0

    for match in training_matches:
        _, _, _, _, home_id, away_id, hg, ag = match

        hi = team_index[home_id]
        ai = team_index[away_id]

        home_scored[hi] += hg
        home_conceded[hi] += ag
        home_games[hi] += 1

        away_scored[ai] += ag
        away_conceded[ai] += hg
        away_games[ai] += 1

        total_home_goals += hg
        total_away_goals += ag

    number_of_matches = len(training_matches)

    if number_of_matches == 0:
        raise ValueError("No training matches available.")

    league_home_avg = total_home_goals / number_of_matches
    league_away_avg = total_away_goals / number_of_matches

    # Prevent division by zero.
    league_home_avg = max(league_home_avg, 0.1)
    league_away_avg = max(league_away_avg, 0.1)

    home_attack = (
        (home_scored + PRIOR_GAMES * league_home_avg)
        / (home_games + PRIOR_GAMES)
    ) / league_home_avg

    home_defence = (
        (home_conceded + PRIOR_GAMES * league_away_avg)
        / (home_games + PRIOR_GAMES)
    ) / league_away_avg

    away_attack = (
        (away_scored + PRIOR_GAMES * league_away_avg)
        / (away_games + PRIOR_GAMES)
    ) / league_away_avg

    away_defence = (
        (away_conceded + PRIOR_GAMES * league_home_avg)
        / (away_games + PRIOR_GAMES)
    ) / league_home_avg

    return (
        team_index,
        home_attack,
        home_defence,
        away_attack,
        away_defence,
        league_home_avg,
        league_away_avg,
    )


# ---------------------------------------------------------
# CURRENT STANDINGS AFTER MATCHDAY 10
# ---------------------------------------------------------

def calculate_current_table(training_matches, team_ids):
    team_index = {team_id: i for i, team_id in enumerate(team_ids)}

    n = len(team_ids)

    points = np.zeros(n)
    goals_for = np.zeros(n)
    goals_against = np.zeros(n)

    for match in training_matches:
        _, _, _, _, home_id, away_id, hg, ag = match

        hi = team_index[home_id]
        ai = team_index[away_id]

        goals_for[hi] += hg
        goals_against[hi] += ag

        goals_for[ai] += ag
        goals_against[ai] += hg

        if hg > ag:
            points[hi] += 3
        elif hg < ag:
            points[ai] += 3
        else:
            points[hi] += 1
            points[ai] += 1

    return points, goals_for, goals_against


# ---------------------------------------------------------
# RUN MONTE CARLO SIMULATIONS
# ---------------------------------------------------------

def simulate_season(training_matches, future_matches):
    team_ids = sorted({
        match[4] for match in training_matches + future_matches
    } | {
        match[5] for match in training_matches + future_matches
    })

    if len(team_ids) < 4:
        raise ValueError("Not enough teams to simulate this season.")

    (
        team_index,
        home_attack,
        home_defence,
        away_attack,
        away_defence,
        league_home_avg,
        league_away_avg,
    ) = calculate_team_strengths(training_matches, team_ids)

    current_points, current_gf, current_ga = calculate_current_table(
        training_matches,
        team_ids,
    )

    rng = np.random.default_rng(RANDOM_SEED)

    n = len(team_ids)

    points = np.tile(current_points, (N_SIMULATIONS, 1))
    goals_for = np.tile(current_gf, (N_SIMULATIONS, 1))
    goals_against = np.tile(current_ga, (N_SIMULATIONS, 1))

    # Simulate each remaining fixture.
    for match in future_matches:
        _, _, _, _, home_id, away_id, _, _ = match

        hi = team_index[home_id]
        ai = team_index[away_id]

        expected_home_goals = (
            league_home_avg
            * home_attack[hi]
            * away_defence[ai]
        )

        expected_away_goals = (
            league_away_avg
            * away_attack[ai]
            * home_defence[hi]
        )

        expected_home_goals = np.clip(
            expected_home_goals, 0.1, 5.0
        )

        expected_away_goals = np.clip(
            expected_away_goals, 0.1, 5.0
        )

        simulated_home_goals = rng.poisson(
            expected_home_goals, N_SIMULATIONS
        )

        simulated_away_goals = rng.poisson(
            expected_away_goals, N_SIMULATIONS
        )

        goals_for[:, hi] += simulated_home_goals
        goals_against[:, hi] += simulated_away_goals

        goals_for[:, ai] += simulated_away_goals
        goals_against[:, ai] += simulated_home_goals

        home_win = simulated_home_goals > simulated_away_goals
        away_win = simulated_home_goals < simulated_away_goals
        draw = simulated_home_goals == simulated_away_goals

        points[:, hi] += 3 * home_win + draw
        points[:, ai] += 3 * away_win + draw

    # Final ranking:
    # 1. Points
    # 2. Goal difference
    # 3. Goals scored
    goal_difference = goals_for - goals_against

    final_ranks = np.zeros((N_SIMULATIONS, n), dtype=int)

    for sim in range(N_SIMULATIONS):
        order = np.lexsort((
            -goals_for[sim],
            -goal_difference[sim],
            -points[sim],
        ))

        final_ranks[sim, order] = np.arange(1, n + 1)

    results = []

    for i, team_id in enumerate(team_ids):
        results.append({
            "team_id": team_id,
            "title_probability": float(
                np.mean(final_ranks[:, i] == 1)
            ),
            "top_four_probability": float(
                np.mean(final_ranks[:, i] <= min(4, n))
            ),
            "relegation_probability": float(
                np.mean(final_ranks[:, i] > max(0, n - 2))
            ),
            "expected_points": float(
                np.mean(points[:, i])
            ),
        })

    return results


# ---------------------------------------------------------
# SAVE RESULTS TO POSTGRESQL
# ---------------------------------------------------------

def save_results(conn, league_id, season, results):
    with conn.transaction():
        with conn.cursor() as cur:

            # Replace only this league-season-matchday result.
            cur.execute(
                """
                DELETE FROM analytics.sim_results
                WHERE league_id = %s
                  AND season_start_year = %s
                  AND as_of_matchday = %s;
                """,
                (league_id, season, AS_OF_MATCHDAY),
            )

            insert_query = """
                INSERT INTO analytics.sim_results (
                    league_id,
                    season_start_year,
                    team_id,
                    simulations_run,
                    title_probability,
                    top_four_probability,
                    relegation_probability,
                    created_at,
                    as_of_matchday,
                    expected_points
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s,
                    CURRENT_TIMESTAMP, %s, %s
                );
            """

            values = [
                (
                    league_id,
                    season,
                    row["team_id"],
                    N_SIMULATIONS,
                    row["title_probability"],
                    row["top_four_probability"],
                    row["relegation_probability"],
                    AS_OF_MATCHDAY,
                    row["expected_points"],
                )
                for row in results
            ]

            cur.executemany(insert_query, values)


# ---------------------------------------------------------
# MAIN PIPELINE
# ---------------------------------------------------------

def run():
    load_project_env()

    conn = get_database_connection()

    try:
        matches = fetch_matches(conn)

        if not matches:
            raise RuntimeError("No usable match data found.")

        grouped = defaultdict(list)

        for match in matches:
            league_id = match[0]
            league = match[1]
            season = match[2]

            grouped[(league_id, league, season)].append(match)

        total_saved = 0
        skipped = 0

        print("\nMONTE CARLO SIMULATION STARTED")
        print("Simulations per season:", N_SIMULATIONS)
        print("Starting matchday:", AS_OF_MATCHDAY)

        for (league_id, league, season), season_matches in sorted(
            grouped.items(),
            key=lambda item: (item[0][1], item[0][2]),
        ):

            training_matches = [
                m for m in season_matches
                if m[3] <= AS_OF_MATCHDAY
            ]

            future_matches = [
                m for m in season_matches
                if m[3] > AS_OF_MATCHDAY
            ]

            if not training_matches or not future_matches:
                print(
                    f"SKIPPED: {league} {season} "
                    "(insufficient matchday data)"
                )
                skipped += 1
                continue

            try:
                results = simulate_season(
                    training_matches,
                    future_matches,
                )

                save_results(
                    conn,
                    league_id,
                    season,
                    results,
                )

                total_saved += len(results)

                print(
                    f"COMPLETED: {league} {season} | "
                    f"Training matches: {len(training_matches)} | "
                    f"Remaining fixtures: {len(future_matches)} | "
                    f"Teams: {len(results)}"
                )

            except Exception as exc:
                print(
                    f"FAILED: {league} {season}: {exc}"
                )
                raise

        print("\nMONTE CARLO SIMULATION COMPLETED")
        print("Team-season records saved:", total_saved)
        print("League-seasons skipped:", skipped)

    finally:
        conn.close()


if __name__ == "__main__":
    run()
