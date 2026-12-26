"""Download every league-season to data/raw/ (the raw layer).

Saves 32 match files (bl1_2010.json ... bl2_2025.json) and 32 official
table files (data/raw/tables/). Existing files are skipped, so it is safe
to re-run. Waits 1 second between calls to be kind to the volunteer API.

Run:  python -m src.extract.fetch_all
"""
import json
import logging
import time

import requests

from src.config import BASE_URL, LEAGUES, RAW_DIR, RAW_TABLE_DIR, SEASONS

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)


def get_data(path, retries=3):
    """Call one endpoint, return JSON or None after `retries` failed attempts."""
    for attempt in range(1, retries + 1):
        try:
            response = requests.get(f"{BASE_URL}/{path}", timeout=30)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as error:
            log.warning("Failed (%s/%s): %s -> %s", attempt, retries, path, error)
            time.sleep(2 * attempt)
        finally:
            time.sleep(1)
    return None


def fetch_one(endpoint, league, season, target):
    """Fetch one endpoint for one league-season unless the file exists."""
    if target.exists():
        return
    data = get_data(f"{endpoint}/{league}/{season}")
    if data:
        target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        log.info("%s %s %s -> %s rows", endpoint, league, season, len(data))
    else:
        log.error("No data saved for %s %s %s", endpoint, league, season)


def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    RAW_TABLE_DIR.mkdir(parents=True, exist_ok=True)
    for league in LEAGUES:
        for season in SEASONS:
            fetch_one("getmatchdata", league, season, RAW_DIR / f"{league}_{season}.json")
            fetch_one("getbltable", league, season, RAW_TABLE_DIR / f"{league}_{season}_table.json")
    n_matches = len(list(RAW_DIR.glob("*.json")))
    n_tables = len(list(RAW_TABLE_DIR.glob("*.json")))
    log.info("Done. Match files: %s/32, table files: %s/32", n_matches, n_tables)


if __name__ == "__main__":
    main()
