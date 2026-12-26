
"""
Bundesliga Match Intelligence
Phase 8: Elo Model Backtesting

Training period: 2010–2018
Testing period: 2019–2025

Predictions are made before each match result is used
to update the Elo ratings.
"""

import csv
import math
from pathlib import Path
from collections import defaultdict

from src.models.elo_model import (
    load_project_env,
    get_database_connection,
)

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

INITIAL_RATING = 1500.0
HOME_ADVANTAGE = 60.0
K_FACTOR = 20.0

TRAIN_START = 2010
TRAIN_END = 2018

TEST_START = 2019
TEST_END = 2025

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = PROJECT_ROOT / "outputs"

# --------------------------------------------------
# DATABASE
# --------------------------------------------------

def fetch_matches():

    load_project_env()

    conn = get_database_connection()

    query = """
        SELECT
            m.match_id,
            m.league_id,
            l.league_shortcut,
            m.season_start_year,
            m.match_datetime,
            m.home_team_id,
            m.away_team_id,
            m.home_goals,
            m.away_goals
        FROM analytics.fact_match m
        JOIN analytics.dim_league l
            ON m.league_id = l.league_id
        WHERE
            m.is_finished = TRUE
            AND m.match_datetime IS NOT NULL
            AND m.home_team_id IS NOT NULL
            AND m.away_team_id IS NOT NULL
            AND m.home_team_id <> m.away_team_id
            AND m.home_goals IS NOT NULL
            AND m.away_goals IS NOT NULL
        ORDER BY
            m.match_datetime,
            m.match_id;
    """

    try:
        with conn.cursor() as cur:
            cur.execute(query)
            rows = cur.fetchall()
    finally:
        conn.close()

    return rows


# --------------------------------------------------
# ELO CALCULATIONS
# --------------------------------------------------

def expected_home_score(home_rating, away_rating):

    adjusted_home = home_rating + HOME_ADVANTAGE

    return 1 / (
        1 + 10 ** ((away_rating - adjusted_home) / 400)
    )


def get_actual_home_score(home_goals, away_goals):

    if home_goals > away_goals:
        return 1.0

    if home_goals < away_goals:
        return 0.0

    return 0.5


def update_ratings(
    home_rating,
    away_rating,
    actual_home_score
):

    expected = expected_home_score(
        home_rating,
        away_rating
    )

    expected_away = 1 - expected
    actual_away = 1 - actual_home_score

    new_home = (
        home_rating
        + K_FACTOR * (actual_home_score - expected)
    )

    new_away = (
        away_rating
        + K_FACTOR * (actual_away - expected_away)
    )

    return new_home, new_away


# --------------------------------------------------
# PREDICTION PROBABILITIES
# --------------------------------------------------

def get_probabilities(
    home_rating,
    away_rating,
    draw_probability
):

    expected_home = expected_home_score(
        home_rating,
        away_rating
    )

    # Use the training-period draw frequency.
    # Distribute remaining probability between
    # home win and away win using Elo expectation.

    home_win = (1 - draw_probability) * expected_home

    away_win = (1 - draw_probability) * (
        1 - expected_home
    )

    draw = draw_probability

    return {
        "home": home_win,
        "draw": draw,
        "away": away_win
    }


# --------------------------------------------------
# BACKTESTING
# --------------------------------------------------

def run_backtesting():

    print("=" * 55)
    print("BUNDESLIGA MATCH INTELLIGENCE")
    print("ELO MODEL BACKTESTING")
    print("=" * 55)

    matches = fetch_matches()

    print(f"\nTotal usable matches: {len(matches):,}")

    training_matches = [
        m for m in matches
        if TRAIN_START <= m[3] <= TRAIN_END
    ]

    testing_matches = [
        m for m in matches
        if TEST_START <= m[3] <= TEST_END
    ]

    print(
        f"Training matches: {len(training_matches):,}"
    )

    print(
        f"Testing matches: {len(testing_matches):,}"
    )

    if len(training_matches) != 5508:
        raise ValueError(
            "Unexpected training match count. "
            f"Expected 5508, received {len(training_matches)}."
        )

    if len(testing_matches) != 4284:
        raise ValueError(
            "Unexpected testing match count. "
            f"Expected 4284, received {len(testing_matches)}."
        )

    # ------------------------------------------------
    # Calculate draw frequency from training data only
    # ------------------------------------------------

    training_draws = sum(
        1 for m in training_matches
        if m[7] == m[8]
    )

    draw_probability = (
        training_draws / len(training_matches)
    )

    print(
        f"\nTraining-period draw probability: "
        f"{draw_probability:.4f}"
    )

    # ------------------------------------------------
    # Process all matches chronologically.
    # Ratings are maintained separately per league.
    # ------------------------------------------------

    ratings = defaultdict(
        lambda: INITIAL_RATING
    )

    predictions = []

    correct_predictions = 0
    total_brier_score = 0.0
    total_log_loss = 0.0

    test_outcomes = defaultdict(int)

    for index, match in enumerate(matches, start=1):

        (
            match_id,
            league_id,
            league,
            season,
            match_datetime,
            home_team,
            away_team,
            home_goals,
            away_goals
        ) = match

        home_key = (league_id, home_team)
        away_key = (league_id, away_team)

        home_rating = ratings[home_key]
        away_rating = ratings[away_key]

        actual = get_actual_home_score(
            home_goals,
            away_goals
        )

        # --------------------------------------------
        # Make predictions BEFORE updating ratings.
        # --------------------------------------------

        if TEST_START <= season <= TEST_END:

            probabilities = get_probabilities(
                home_rating,
                away_rating,
                draw_probability
            )

            actual_result = (
                "home" if home_goals > away_goals
                else "away" if home_goals < away_goals
                else "draw"
            )

            predicted_result = max(
                probabilities,
                key=probabilities.get
            )

            if predicted_result == actual_result:
                correct_predictions += 1

            actual_vector = {
                "home": 1 if actual_result == "home" else 0,
                "draw": 1 if actual_result == "draw" else 0,
                "away": 1 if actual_result == "away" else 0
            }

            brier = sum(
                (
                    probabilities[result]
                    - actual_vector[result]
                ) ** 2
                for result in ("home", "draw", "away")
            )

            total_brier_score += brier

            actual_probability = max(
                probabilities[actual_result],
                1e-15
            )

            total_log_loss -= math.log(
                actual_probability
            )

            test_outcomes[actual_result] += 1

            predictions.append({
                "match_id": match_id,
                "league": league,
                "season": season,
                "match_datetime": match_datetime,
                "home_rating_before": round(home_rating, 3),
                "away_rating_before": round(away_rating, 3),
                "home_goals": home_goals,
                "away_goals": away_goals,
                "predicted_result": predicted_result,
                "actual_result": actual_result,
                "home_win_probability": round(
                    probabilities["home"], 6
                ),
                "draw_probability": round(
                    probabilities["draw"], 6
                ),
                "away_win_probability": round(
                    probabilities["away"], 6
                ),
                "brier_score": round(brier, 6)
            })

        # --------------------------------------------
        # Update ratings AFTER prediction.
        # This also updates ratings during training.
        # --------------------------------------------

        new_home, new_away = update_ratings(
            home_rating,
            away_rating,
            actual
        )

        ratings[home_key] = new_home
        ratings[away_key] = new_away

        if index % 1000 == 0:
            print(
                f"Processed {index:,} / "
                f"{len(matches):,} matches..."
            )

    # ------------------------------------------------
    # EVALUATION
    # ------------------------------------------------

    total_test = len(predictions)

    accuracy = correct_predictions / total_test

    average_brier = total_brier_score / total_test

    average_log_loss = total_log_loss / total_test

    print("\n" + "=" * 55)
    print("OVERALL BACKTEST RESULTS")
    print("=" * 55)

    print(f"Test matches: {total_test:,}")

    print(
        f"Correct predictions: {correct_predictions:,}"
    )

    print(
        f"Prediction accuracy: {accuracy * 100:.2f}%"
    )

    print(
        f"Multiclass Brier score: {average_brier:.4f}"
    )

    print(
        f"Log loss: {average_log_loss:.4f}"
    )

    print("\nActual test outcomes:")

    for result in ("home", "draw", "away"):
        count = test_outcomes[result]

        print(
            f"{result.title():<10} "
            f"{count:>6,} "
            f"({count / total_test * 100:.2f}%)"
        )

    # ------------------------------------------------
    # LEAGUE-LEVEL RESULTS
    # ------------------------------------------------

    print("\n" + "=" * 55)
    print("LEAGUE-LEVEL RESULTS")
    print("=" * 55)

    for league in ("bl1", "bl2"):

        league_rows = [
            p for p in predictions
            if p["league"] == league
        ]

        league_correct = sum(
            1 for p in league_rows
            if p["predicted_result"] == p["actual_result"]
        )

        league_accuracy = (
            league_correct / len(league_rows)
        )

        league_brier = sum(
            p["brier_score"] for p in league_rows
        ) / len(league_rows)

        print(f"\nLeague: {league}")
        print(f"Matches: {len(league_rows):,}")

        print(
            f"Accuracy: {league_accuracy * 100:.2f}%"
        )

        print(
            f"Brier score: {league_brier:.4f}"
        )

    # ------------------------------------------------
    # SAVE PREDICTIONS
    # ------------------------------------------------

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    output_file = (
        OUTPUT_DIR / "elo_backtest_predictions.csv"
    )

    with output_file.open(
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=predictions[0].keys()
        )

        writer.writeheader()
        writer.writerows(predictions)

    print("\nPredictions saved to:")
    print(output_file)

    print("\n" + "=" * 55)
    print("ELO BACKTESTING COMPLETED SUCCESSFULLY")
    print("=" * 55)


if __name__ == "__main__":
    run_backtesting()
