"""
Phase 8: Elo prediction calibration evaluation.

Reads the saved backtest predictions and checks whether
predicted probabilities match observed outcomes.
"""

import csv
from pathlib import Path
from collections import defaultdict

PROJECT_ROOT = Path(__file__).resolve().parents[2]

INPUT_FILE = (
    PROJECT_ROOT / "outputs" / "elo_backtest_predictions.csv"
)

OUTPUT_FILE = (
    PROJECT_ROOT / "outputs" / "elo_calibration_report.csv"
)

OUTCOMES = ("home", "draw", "away")
BINS = 10


def run_calibration():

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Backtest file not found: {INPUT_FILE}"
        )

    with INPUT_FILE.open(
        "r",
        newline="",
        encoding="utf-8"
    ) as file:
        rows = list(csv.DictReader(file))

    if not rows:
        raise ValueError("Backtest CSV is empty.")

    print("=" * 60)
    print("ELO MODEL CALIBRATION EVALUATION")
    print("=" * 60)

    print(f"\nPredictions loaded: {len(rows):,}")

    report = []

    # ------------------------------------------------
    # Class-wise calibration
    # ------------------------------------------------

    for outcome in OUTCOMES:

        probability_column = {
            "home": "home_win_probability",
            "draw": "draw_probability",
            "away": "away_win_probability"
        }[outcome]

        print(f"\n{outcome.upper()} PROBABILITY CALIBRATION")
        print("-" * 60)

        bins = defaultdict(list)

        for row in rows:

            probability = float(
                row[probability_column]
            )

            actual = (
                1 if row["actual_result"] == outcome
                else 0
            )

            bin_index = min(
                int(probability * BINS),
                BINS - 1
            )

            bins[bin_index].append(
                (probability, actual)
            )

        for bin_index in range(BINS):

            values = bins[bin_index]

            if not values:
                continue

            average_probability = sum(
                p for p, _ in values
            ) / len(values)

            observed_frequency = sum(
                actual for _, actual in values
            ) / len(values)

            print(
                f"{bin_index / BINS:.1f}-{(bin_index + 1) / BINS:.1f}"
                f" | Matches: {len(values):4d}"
                f" | Predicted: {average_probability:.3f}"
                f" | Observed: {observed_frequency:.3f}"
            )

            report.append({
                "outcome": outcome,
                "probability_bin": (
                    f"{bin_index / BINS:.1f}-"
                    f"{(bin_index + 1) / BINS:.1f}"
                ),
                "matches": len(values),
                "average_predicted_probability": round(
                    average_probability, 6
                ),
                "observed_frequency": round(
                    observed_frequency, 6
                )
            })

    # ------------------------------------------------
    # Top-prediction confidence calibration
    # ------------------------------------------------

    confidence_bins = defaultdict(list)

    for row in rows:

        probability_columns = {
            "home": "home_win_probability",
            "draw": "draw_probability",
            "away": "away_win_probability"
        }

        probabilities = {
            outcome: float(
                row[probability_columns[outcome]]
            )
            for outcome in OUTCOMES
        }

        predicted = max(
            probabilities,
            key=probabilities.get
        )

        confidence = probabilities[predicted]

        correct = (
            1 if predicted == row["actual_result"]
            else 0
        )

        bin_index = min(
            int(confidence * BINS),
            BINS - 1
        )

        confidence_bins[bin_index].append(
            (confidence, correct)
        )

    print("\n" + "=" * 60)
    print("TOP-PREDICTION CONFIDENCE CALIBRATION")
    print("=" * 60)

    print(
        "Confidence range | Matches | Avg confidence | "
        "Actual accuracy"
    )

    for bin_index in range(BINS):

        values = confidence_bins[bin_index]

        if not values:
            continue

        avg_confidence = sum(
            confidence for confidence, _ in values
        ) / len(values)

        actual_accuracy = sum(
            correct for _, correct in values
        ) / len(values)

        print(
            f"{bin_index / BINS:.1f}-{(bin_index + 1) / BINS:.1f}"
            f"       | {len(values):7d}"
            f" | {avg_confidence:.3f}"
            f"          | {actual_accuracy:.3f}"
        )

    # ------------------------------------------------
    # Save calibration report
    # ------------------------------------------------

    with OUTPUT_FILE.open(
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        fieldnames = [
            "outcome",
            "probability_bin",
            "matches",
            "average_predicted_probability",
            "observed_frequency"
        ]

        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames
        )

        writer.writeheader()
        writer.writerows(report)

    print("\nCalibration report saved:")
    print(OUTPUT_FILE)

    print("\nCALIBRATION EVALUATION COMPLETED.")


if __name__ == "__main__":
    run_calibration()