
import json
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw"
REPORT_DIR = ROOT / "data" / "reports"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

rows = []

for file_path in sorted(RAW_DIR.glob("*.json")):
    with file_path.open("r", encoding="utf-8") as f:
        matches = json.load(f)

    for match in matches:
        for result in match.get("matchResults", []):
            if result.get("resultTypeID") == 0:
                rows.append({
                    "file": file_path.name,
                    "match_id": match.get("matchID"),
                    "date": match.get("matchDateTime"),
                    "league": match.get("leagueShortcut"),
                    "season": match.get("leagueSeason"),
                    "matchday": (match.get("group") or {}).get("groupName"),
                    "home_team": (match.get("team1") or {}).get("teamName"),
                    "away_team": (match.get("team2") or {}).get("teamName"),
                    "finished": match.get("matchIsFinished"),
                    "result_name": result.get("resultName"),
                    "result_type_id": result.get("resultTypeID"),
                    "result_type_kind": result.get("resultTypeKind"),
                    "home_goals": result.get("pointsTeam1"),
                    "away_goals": result.get("pointsTeam2"),
                    "result_description": result.get("resultDescription")
                })

df = pd.DataFrame(rows)
output = REPORT_DIR / "result_type_zero_audit.csv"
df.to_csv(output, index=False)

print("Records with resultTypeID = 0:", len(df))
print("\nFinished status:")
print(df["finished"].value_counts(dropna=False))

print("\nResult names:")
print(df["result_name"].value_counts(dropna=False))

print("\nSample records:")
print(df.head(20).to_string(index=False))

print("\nSaved report:", output)
