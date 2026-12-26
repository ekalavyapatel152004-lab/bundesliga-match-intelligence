"""
Fetch Bundesliga and 2. Bundesliga match data from OpenLigaDB.

Run from the project root:
    python -m src.extract.fetch_seasons
    python -m src.extract.fetch_seasons --force
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
REPORT_DIR = PROJECT_ROOT / "data" / "reports"
LEAGUES = {"bl1": "Bundesliga", "bl2": "2. Bundesliga"}
SEASONS = range(2010, 2026)
BASE_URL = "https://api.openligadb.de/getmatchdata/{league}/{season}"
MIN_REQUEST_INTERVAL_SECONDS = 1.1
EXPECTED_MATCHES_PER_SEASON = 306

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("bundesliga.extract")


def build_session() -> requests.Session:
    session = requests.Session()
    retry = Retry(
        total=3,
        connect=3,
        read=3,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET"]),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.headers.update({"User-Agent": "Bundesliga-Match-Intelligence/1.0"})
    return session


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    with temp_path.open("w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
    os.replace(temp_path, path)


def fetch_one(session: requests.Session, league: str, season: int) -> tuple[str, int, str]:
    filename = f"{league}_{season}.json"
    destination = RAW_DIR / filename

    if destination.exists():
        try:
            with destination.open("r", encoding="utf-8") as file:
                cached = json.load(file)
            if isinstance(cached, list):
                return "cached", len(cached), ""
        except (OSError, json.JSONDecodeError):
            logger.warning("Cached file %s is invalid; downloading again.", filename)

    url = BASE_URL.format(league=league, season=season)
    try:
        response = session.get(url, timeout=(15, 60))
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            raise ValueError(f"API returned {type(payload).__name__}, expected a list")
        atomic_write_json(destination, payload)
        return ("success" if payload else "empty"), len(payload), ""
    except Exception as exc:
        return "failed", 0, f"{type(exc).__name__}: {exc}"


def run(force: bool = False) -> pd.DataFrame:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    if force:
        for path in RAW_DIR.glob("*.json"):
            path.unlink()

    session = build_session()
    records: list[dict[str, Any]] = []
    last_request_at = 0.0
    total = len(LEAGUES) * len(SEASONS)
    counter = 0

    for league, league_name in LEAGUES.items():
        for season in SEASONS:
            counter += 1
            filename = f"{league}_{season}.json"
            cached_path = RAW_DIR / filename
            if cached_path.exists() and not force:
                status, count, error = fetch_one(session, league, season)
            else:
                wait = MIN_REQUEST_INTERVAL_SECONDS - (time.monotonic() - last_request_at)
                if last_request_at and wait > 0:
                    time.sleep(wait)
                status, count, error = fetch_one(session, league, season)
                last_request_at = time.monotonic()

            records.append({
                "league_shortcut": league,
                "league_name": league_name,
                "season": season,
                "file_name": filename,
                "status": status,
                "match_count": count,
                "expected_match_count": EXPECTED_MATCHES_PER_SEASON,
                "error": error,
                "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            })
            logger.info("[%02d/%02d] %s %s: %s (%s matches)",
                        counter, total, league, season, status, count)

    manifest = pd.DataFrame(records)
    manifest.to_csv(REPORT_DIR / "collection_manifest.csv", index=False)

    completeness = manifest.copy()
    completeness["is_complete"] = (
        completeness["status"].isin(["success", "cached"])
        & (completeness["match_count"] == EXPECTED_MATCHES_PER_SEASON)
    )
    completeness["is_empty_or_unavailable"] = completeness["status"].isin(["empty", "failed"])
    completeness.to_csv(REPORT_DIR / "season_completeness.csv", index=False)

    logger.info("Extraction finished. Complete collections: %d/%d",
                int(completeness["is_complete"].sum()), len(completeness))
    logger.info("Manifest: %s", REPORT_DIR / "collection_manifest.csv")
    logger.info("Completeness: %s", REPORT_DIR / "season_completeness.csv")
    return completeness


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch OpenLigaDB season match data.")
    parser.add_argument("--force", action="store_true", help="Delete cached JSON and download again.")
    args = parser.parse_args()
    run(force=args.force)
