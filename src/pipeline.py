"""One-command pipeline entry point.

Run:  python -m src.pipeline --mode full
      python -m src.pipeline --mode incremental

Stages are added step by step: extract -> transform -> load -> quality -> marts.
"""
import argparse


def main():
    parser = argparse.ArgumentParser(description="Bundesliga Match Intelligence pipeline")
    parser.add_argument("--mode", choices=["full", "incremental"], default="incremental")
    args = parser.parse_args()
    print(f"Pipeline mode: {args.mode}")
    print("TODO: extract -> transform -> load -> quality checks -> marts")


if __name__ == "__main__":
    main()
