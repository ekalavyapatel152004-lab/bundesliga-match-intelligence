import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw"


def _parse_matchday(group):
    name = (group or {}).get("groupName")
    if name:
        match = re.search(r"(\d+)", str(name))
        if match:
            return int(match.group(1))

    order = (group or {}).get("groupOrderID")
    return int(order) if order is not None else None


def _parse_goal_minute(raw_minute):
    """
    Convert OpenLigaDB goal-minute values to a normal elapsed minute.

    Examples:
      23     -> 23
      90     -> 90
      901    -> 91   (90 + 1)
      902    -> 92   (90 + 2)
      451    -> 46   (45 + 1)
      "90+1" -> 91

    OpenLigaDB may encode stoppage time as digits joined together,
    such as 901 for 90+1. PostgreSQL stores the elapsed minute as 91.
    """
    if raw_minute is None or raw_minute == "":
        return None

    # Handle an explicit string format such as "90+1".
    text_value = str(raw_minute).strip()
    plus_match = re.fullmatch(r"(\d+)\s*\+\s*(\d+)", text_value)
    if plus_match:
        return int(plus_match.group(1)) + int(plus_match.group(2))

    # Convert numeric values safely.
    try:
        minute_value = int(raw_minute)
    except (TypeError, ValueError):
        raise ValueError(f"Invalid goal minute: {raw_minute!r}")

    if minute_value < 0:
        raise ValueError(f"Goal minute cannot be negative: {raw_minute!r}")

    # Encoded stoppage time: 901 means 90+1, 451 means 45+1.
    if minute_value >= 100:
        encoded = str(minute_value)
        base_minute = int(encoded[:-1])
        added_minute = int(encoded[-1])
        return base_minute + added_minute

    return minute_value


def _full_time_result(match):
    results = match.get("matchResults") or []
    candidates = []

    for result in results:
        name = str(result.get("resultName") or "").strip().casefold()
        description = str(result.get("resultDescription") or "").casefold()
        kind = str(result.get("resultTypeKind") or "").casefold()

        if (
            name == "endergebnis"
            or "ende der offiziellen spielzeit" in description
            or kind == "after90minutes"
            or result.get("resultTypeID") == 2
        ):
            candidates.append(result)

    if not candidates:
        return None

    # Prefer explicitly documented After90Minutes, then resultTypeID 2.
    candidates.sort(
        key=lambda result: (
            str(result.get("resultTypeKind") or "").casefold() == "after90minutes",
            result.get("resultTypeID") == 2,
        ),
        reverse=True,
    )

    chosen = candidates[0]
    if chosen.get("pointsTeam1") is None or chosen.get("pointsTeam2") is None:
        return None

    return chosen


def load_raw_matches():
    records = []

    for path in sorted(RAW_DIR.glob("*.json")):
        with path.open("r", encoding="utf-8") as file:
            payload = json.load(file)

        if not isinstance(payload, list):
            raise ValueError(f"{path.name} does not contain a JSON list")

        for match in payload:
            records.append((path.name, match))

    return records


def transform_all():
    matches = []
    teams = {}
    venues = {}
    goals = []
    rejected = []

    for filename, match in load_raw_matches():
        match_id = match.get("matchID")
        league_shortcut = match.get("leagueShortcut")
        season = match.get("leagueSeason")
        team1 = match.get("team1") or {}
        team2 = match.get("team2") or {}

        if (
            not match_id
            or not league_shortcut
            or season is None
            or not team1.get("teamId")
            or not team2.get("teamId")
        ):
            rejected.append({
                "file": filename,
                "match_id": match_id,
                "reason": "missing match, league, season or team identifier",
            })
            continue

        result = _full_time_result(match) if match.get("matchIsFinished") else None

        if match.get("matchIsFinished") and result is None:
            rejected.append({
                "file": filename,
                "match_id": match_id,
                "reason": "finished match has no identifiable full-time result",
            })

        home_goals = result.get("pointsTeam1") if result else None
        away_goals = result.get("pointsTeam2") if result else None

        league_name = match.get("leagueName") or league_shortcut
        # Keep canonical league names consistent across seasons.
        if league_shortcut == "bl1":
            league_name = "Bundesliga"
        elif league_shortcut == "bl2":
            league_name = "2. Bundesliga"

        for team in (team1, team2):
            teams[int(team["teamId"])] = {
                "source_team_id": int(team["teamId"]),
                "team_name": (
                    team.get("teamName")
                    or team.get("shortName")
                    or f"Team {team['teamId']}"
                ),
                "short_name": team.get("shortName"),
            }

        location = match.get("location") or {}
        venue_id = location.get("locationID")
        venue_name = location.get("locationStadium")
        city = location.get("locationCity")

        if venue_id is not None and venue_name:
            venues[int(venue_id)] = {
                "source_venue_id": int(venue_id),
                "venue_name": venue_name,
                "city": city,
            }

        match_datetime = (
            match.get("matchDateTimeUTC") or match.get("matchDateTime")
        )
        if match_datetime:
            # PostgreSQL timestamptz accepts ISO strings with or without Z.
            match_datetime = match_datetime.replace("Z", "+00:00")

        matches.append({
            "match_id": int(match_id),
            "league_shortcut": league_shortcut,
            "league_name": league_name,
            "season_start_year": int(season),
            "matchday": _parse_matchday(match.get("group")),
            "match_datetime": match_datetime,
            "home_source_team_id": int(team1["teamId"]),
            "away_source_team_id": int(team2["teamId"]),
            "venue_source_id": int(venue_id) if venue_id is not None else None,
            "venue_name": venue_name,
            "city": city,
            "home_goals": int(home_goals) if home_goals is not None else None,
            "away_goals": int(away_goals) if away_goals is not None else None,
            "is_finished": bool(match.get("matchIsFinished", False)),
            "attendance": (
                int(match["numberOfViewers"])
                if match.get("numberOfViewers") is not None
                else None
            ),
            "source_payload": json.dumps(match, ensure_ascii=False),
        })

        if result:
            for goal in (match.get("goals") or []):
                scoring_source_id = goal.get("scoringTeamId")

                try:
                    parsed_minute = _parse_goal_minute(goal.get("matchMinute"))
                except ValueError as error:
                    rejected.append({
                        "file": filename,
                        "match_id": match_id,
                        "reason": str(error),
                    })
                    continue

                goals.append({
                    "match_id": int(match_id),
                    "scoring_source_team_id": (
                        int(scoring_source_id)
                        if scoring_source_id is not None
                        else None
                    ),
                    "player_name": goal.get("goalGetterName"),
                    "minute": parsed_minute,
                    "score_home": (
                        int(goal["scoreTeam1"])
                        if goal.get("scoreTeam1") is not None
                        else None
                    ),
                    "score_away": (
                        int(goal["scoreTeam2"])
                        if goal.get("scoreTeam2") is not None
                        else None
                    ),
                    "is_penalty": goal.get("isPenalty"),
                    "is_own_goal": goal.get("isOwnGoal"),
                    "source_payload": json.dumps(goal, ensure_ascii=False),
                })

    return matches, list(teams.values()), list(venues.values()), goals, rejected
