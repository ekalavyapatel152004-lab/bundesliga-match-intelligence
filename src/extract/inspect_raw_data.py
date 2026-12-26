"""
Inspect downloaded OpenLigaDB JSON files without assuming which result type
represents the final score.

Run from the project root:
    python -m src.extract.inspect_raw_data
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
REPORT_DIR = PROJECT_ROOT / "data" / "reports"


def load_match_files() -> list[tuple[Path, list[dict[str, Any]]]]:
    loaded = []
    for path in sorted(RAW_DIR.glob("*.json")):
        try:
            with path.open("r", encoding="utf-8") as file:
                payload = json.load(file)
            if isinstance(payload, list):
                loaded.append((path, payload))
            else:
                print(f"SKIP {path.name}: JSON root is not a list")
        except (OSError, json.JSONDecodeError) as exc:
            print(f"SKIP {path.name}: {exc}")
    return loaded


def run() -> dict[str, Any]:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    files = load_match_files()
    all_matches: list[dict[str, Any]] = []
    result_inventory: Counter[tuple[str, str]] = Counter()
    field_counts: Counter[str] = Counter()

    for path, matches in files:
        print(f"{path.name}: {len(matches)} matches")
        for match in matches:
            if not isinstance(match, dict):
                continue
            all_matches.append(match)
            field_counts.update(match.keys())
            for result in match.get("matchResults") or []:
                if isinstance(result, dict):
                    name = str(result.get("resultName", "<missing>"))
                    type_id = str(result.get("resultTypeID", "<missing>"))
                    result_inventory[(name, type_id)] += 1

    if all_matches:
        print("\nFULL SAMPLE MATCH OBJECT (first available match):")
        print(json.dumps(all_matches[0], indent=2, ensure_ascii=False))

    result_rows = [
        {"result_name": name, "result_type_id": type_id, "occurrences": count}
        for (name, type_id), count in sorted(result_inventory.items())
    ]
    pd.DataFrame(result_rows, columns=["result_name", "result_type_id", "occurrences"]).to_csv(
        REPORT_DIR / "result_type_inventory.csv", index=False
    )

    field_rows = [{"field_name": field, "occurrences": count} for field, count in field_counts.most_common()]
    pd.DataFrame(field_rows, columns=["field_name", "occurrences"]).to_csv(
        REPORT_DIR / "match_field_inventory.csv", index=False
    )

    summary = {
        "files_loaded": len(files),
        "matches_inspected": len(all_matches),
        "result_types_found": len(result_rows),
        "result_inventory_path": str(REPORT_DIR / "result_type_inventory.csv"),
        "field_inventory_path": str(REPORT_DIR / "match_field_inventory.csv"),
    }
    print("\nINSPECTION SUMMARY")
    for key, value in summary.items():
        print(f"{key}: {value}")
    print("\nResult type inventory:")
    if result_rows:
        print(pd.DataFrame(result_rows).to_string(index=False))
    else:
        print("No matchResults entries found in the available raw files.")
    return summary


if __name__ == "__main__":
    run()
