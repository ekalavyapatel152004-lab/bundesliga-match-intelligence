
import json
import time
from pathlib import Path

import requests

BASE_URL = "https://api.openligadb.de/getbltable"
OUTPUT_DIR = Path("data/raw/official_tables")

LEAGUES = ["bl1", "bl2"]
SEASONS = range(2010, 2026)

HEADERS = {"User-Agent": "Bundesliga-Match-Intelligence/1.0"}


def fetch_table(session, league, season):
    url = f"{BASE_URL}/{league}/{season}"

    for attempt in range(1, 4):
        try:
            response = session.get(
                url,
                headers=HEADERS,
                timeout=30
            )
            response.raise_for_status()

            data = response.json()

            if not isinstance(data, list):
                raise ValueError("Unexpected API response format")

            if not data:
                print(f"WARNING: Empty table: {league}/{season}")

            return data

        except (requests.RequestException, ValueError) as error:
            print(
                f"Attempt {attempt}/3 failed "
                f"for {league}/{season}: {error}"
            )

            if attempt < 3:
                time.sleep(3 * attempt)

    raise RuntimeError(
        f"Could not download {league}/{season}"
    )


def run():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    successful = 0
    failed = []

    for league in LEAGUES:
        for season in SEASONS:
            file_path = OUTPUT_DIR / f"{league}_{season}.json"

            try:
                if file_path.exists():
                    print(f"Already downloaded: {file_path}")
                    successful += 1
                    continue

                data = fetch_table(session, league, season)

                with file_path.open(
                    "w",
                    encoding="utf-8"
                ) as file:
                    json.dump(
                        data,
                        file,
                        ensure_ascii=False,
                        indent=2
                    )

                successful += 1
                print(
                    f"Saved {league}/{season}: "
                    f"{len(data)} teams"
                )

            except Exception as error:
                failed.append(f"{league}/{season}: {error}")
                print(f"FAILED: {league}/{season}")

            finally:
                time.sleep(1.2)

    print("\nEXTRACTION SUMMARY")
    print("Successful:", successful)
    print("Failed:", len(failed))

    for error in failed:
        print(error)

    if failed:
        raise RuntimeError("Some official tables failed to download.")


if __name__ == "__main__":
    run()
