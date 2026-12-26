"""Day 1-3: look at the API by hand before writing any parser.

Run:  python -m src.extract.explore
"""
import json

import requests

URL = "https://api.openligadb.de/getmatchdata/bl1/2024"


def main():
    matches = requests.get(URL, timeout=30).json()
    print("Number of matches:", len(matches))

    print("\n=== One full match object ===")
    print(json.dumps(matches[0], indent=2, ensure_ascii=False))

    print("\n=== Result types of the first 3 matches ===")
    for m in matches[:3]:
        print(m["team1"]["teamName"], "vs", m["team2"]["teamName"])
        for r in m.get("matchResults", []):
            print("   ", r["resultName"], "| typeID", r["resultTypeID"],
                  "|", r["pointsTeam1"], "-", r["pointsTeam2"])


if __name__ == "__main__":
    main()
