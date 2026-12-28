"""BashNation monthly giveaway eligibility."""

import json
import sqlite3

from pathlib import Path
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from contextlib import closing

BASE = Path(__file__).resolve().parent
DB = BASE / "data/clan.db"

CLAN_TAG = "#YOURCLANTAG"
EASTERN = ZoneInfo("America/New_York")

DEFAULT_RULES = {
    "minimum_regular": 4,
    "required_wars": {
        "0": 7,
        "1": 10,
        "2": 10,
        "3": 13,
        "4": 16
    },
    "miss_mode": "wars"
}


def connect():

    return sqlite3.connect(
        DB.as_uri() + "?mode=ro",
        uri=True,
        timeout=15
    )


def timestamp(value):

    if not value:
        raise ValueError("Missing timestamp")

    try:
        result = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

    except ValueError:

        result = datetime.strptime(
            value,
            "%Y%m%dT%H%M%S.%fZ"
        ).replace(tzinfo=timezone.utc)

    if result.tzinfo is None:
        result = result.replace(
            tzinfo=timezone.utc
        )

    return result.astimezone(timezone.utc)


def month_bounds(month):

    start = datetime.strptime(
        month, "%Y-%m"
    ).replace(tzinfo=EASTERN)

    if start.month == 12:

        end = start.replace(
            year=start.year + 1,
            month=1
        )

    else:

        end = start.replace(
            month=start.month + 1
        )

    return (
        start.astimezone(timezone.utc),
        end.astimezone(timezone.utc)
    )


# One giveaway can have settings of its own next to its rules. Without them nothing changes.
#   starts_at, ends_at   other limits than the calendar month, for the end of a war
#   lock_early           may lock as soon as no new regular war can still end in time
#   excluded             {player tag: name}, for this giveaway only
#   cwl_limit            the most CWL wars that count
#   full_wars_only       a war counts only when every attack was used
SETTINGS = (
    "starts_at", "ends_at", "lock_early",
    "excluded", "cwl_limit", "full_wars_only"
)

# 23 hours of preparation and 24 hours of battle.
REGULAR_WAR = timedelta(hours=47)


def window(month, rules=None):

    start, end = month_bounds(month)
    rules = rules or {}

    if rules.get("starts_at"):
        start = timestamp(rules["starts_at"])

    if rules.get("ends_at"):
        end = timestamp(rules["ends_at"])

    return start, end


def lock_from(month, rules=None):
    """The first moment this giveaway may lock."""

    _, end = window(month, rules)

    if (rules or {}).get("lock_early"):
        return end - REGULAR_WAR

    return end


def qualify(total, regular, misses, rules=None):

    rules = rules or DEFAULT_RULES

    required = rules["required_wars"].get(
        str(misses)
    )

    regular_needed = max(
        0, rules["minimum_regular"] - regular
    )

    if required is None:

        return {
            "eligible": False,
            "status": "MISS LIMIT EXCEEDED",
            "required_wars": None,
            "wars_needed": None,
            "regular_needed": regular_needed
        }

    needed = max(
        0,
        required - total,
        regular_needed
    )

    return {
        "eligible": needed == 0,
        "status": (
            "QUALIFIED"
            if needed == 0
            else "NOT YET QUALIFIED"
        ),
        "required_wars": required,
        "wars_needed": needed,
        "regular_needed": regular_needed
    }


def load_wars(month, rules=None):

    start, end = window(month, rules)

    wars = {}
    issues = []

    with closing(connect()) as db:

        rows = db.execute("""
            SELECT war_id, war_type, raw_json
            FROM wars
            WHERE state='warEnded'
        """).fetchall()

        rows.extend(db.execute("""
            SELECT war_tag, 'CWL', raw_json
            FROM cwl_wars
            WHERE state='warEnded'
              AND raw_json IS NOT NULL
        """).fetchall())

        rows.extend(db.execute("""
            SELECT war_tag, 'CWL', raw_json
            FROM family_wars
            WHERE state='warEnded'
        """).fetchall())

    for source_id, kind, raw in rows:

        try:

            war = json.loads(raw)

            if war.get("state") != "warEnded":
                continue

            own = war.get("clan", {})
            enemy = war.get("opponent", {})

            if enemy.get("tag") == CLAN_TAG:
                own, enemy = enemy, own

            if own.get("tag") != CLAN_TAG:
                continue

            ended = timestamp(war["endTime"])

            if not start <= ended < end:
                continue

            if ended > datetime.now(timezone.utc):
                raise ValueError("Future final war")

            kind = kind.upper()

            if kind == "CWL":
                kind = "CWL"

            elif kind in ("REGULAR", "NORMAL"):
                kind = "REGULAR"

            else:
                raise ValueError(
                    f"Unknown war type: {kind}"
                )

            key = (
                kind,
                timestamp(war["startTime"]).isoformat(),
                ended.isoformat(),
                enemy["tag"]
            )

            allowance = war.get(
                "attacksPerMember",
                1 if kind == "CWL" else 2
            )

            if allowance != (
                1 if kind == "CWL" else 2
            ):
                raise ValueError(
                    "Unexpected attack allowance"
                )

            members = own.get("members", [])

            if not members:
                raise ValueError("Missing roster")

            if len(members) != war.get("teamSize"):
                raise ValueError("Incomplete roster")

            tags = [m["tag"] for m in members]

            if len(tags) != len(set(tags)):
                raise ValueError("Duplicate roster tags")

            attacks = [
                a for m in members
                for a in m.get("attacks", [])
            ]

            if len(attacks) != own.get("attacks"):
                raise ValueError(
                    "Incomplete attack history"
                )

            orders = [a["order"] for a in attacks]

            if len(orders) != len(set(orders)):
                raise ValueError("Duplicate attack orders")

            participation = []

            for member in members:

                used = len(member.get("attacks", []))

                if used > allowance:
                    raise ValueError(
                        "Invalid attack count"
                    )

                participation.append({
                    "tag": member["tag"],
                    "name": member["name"],
                    "allowed": allowance,
                    "used": used
                })

            evidence = {
                "kind": kind,
                "end": ended.isoformat(),
                "opponent": enemy["name"],
                "opponent_tag": enemy["tag"],
                "members": participation
            }

            if key in wars:

                previous = wars[key]

                previous_counts = {
                    m["tag"]: (m["allowed"], m["used"])
                    for m in previous["members"]
                }

                current_counts = {
                    m["tag"]: (m["allowed"], m["used"])
                    for m in participation
                }

                if previous_counts != current_counts:

                    issues.append(
                        f"Conflicting final records: {key}"
                    )

                continue

            wars[key] = evidence

        except Exception as exc:

            issues.append(
                f"{source_id}: {exc}"
            )

    return sorted(
        wars.values(),
        key=lambda w: w["end"]
    ), issues


def current_roster():

    with closing(connect()) as db:

        row = db.execute("""
            SELECT observed_at, raw_json
            FROM clan_roster_history
            WHERE clan_tag=?
            ORDER BY observed_at DESC
            LIMIT 1
        """, (CLAN_TAG,)).fetchone()

    if not row:
        raise ValueError("No recorded clan roster")

    observed, raw = row

    data = json.loads(raw)

    if isinstance(data, dict):

        data = data.get(
            "memberList",
            data.get("items", [])
        )

    if not isinstance(data, list) or not data:
        raise ValueError("Invalid clan roster")

    roster = {
        member["tag"]: member["name"]
        for member in data
    }

    return observed, roster


def collect(month=None, rules=None):

    month = month or datetime.now(
        EASTERN
    ).strftime("%Y-%m")

    rules = rules or DEFAULT_RULES

    if rules["miss_mode"] not in (
        "attacks", "wars"
    ):
        raise ValueError("Invalid missed attack rule")

    wars, issues = load_wars(month, rules)

    observed, roster = current_roster()

    players = {}

    def entry(tag, name):

        return players.setdefault(tag, {
            "tag": tag,
            "name": name,
            "regular": 0,
            "cwl": 0,
            "total": 0,
            "rostered_wars": 0,
            "missed_attacks": 0,
            "missed_wars": 0,
            "attacks_used": 0,
            "attacks_allowed": 0,
            "current_member": tag in roster,
            "evidence": []
        })

    for tag, name in roster.items():

        entry(tag, name)

    for war in wars:

        for member in war["members"]:

            p = entry(
                member["tag"],
                member["name"]
            )

            used = member["used"]
            allowed = member["allowed"]

            missed = allowed - used

            p["rostered_wars"] += 1

            p["attacks_used"] += used
            p["attacks_allowed"] += allowed

            p["missed_attacks"] += missed

            if missed:
                p["missed_wars"] += 1

            # Provisional policy:
            # A war counts toward participation
            # when at least one attack was used.

            enough = (
                used == allowed
                if rules.get("full_wars_only")
                else used > 0
            )

            if (
                enough
                and war["kind"] == "CWL"
                and rules.get("cwl_limit") is not None
                and p["cwl"] >= rules["cwl_limit"]
            ):
                enough = False

            if enough:

                p["total"] += 1

                if war["kind"] == "CWL":
                    p["cwl"] += 1
                else:
                    p["regular"] += 1

            p["evidence"].append({
                "kind": war["kind"],
                "end": war["end"],
                "opponent": war["opponent"],
                "used": used,
                "allowed": allowed
            })

    for tag, p in players.items():

        if tag in roster:
            p["name"] = roster[tag]

        misses = (
            p["missed_attacks"]
            if rules["miss_mode"] == "attacks"
            else p["missed_wars"]
        )

        p["counted_misses"] = misses

        p.update(qualify(
            p["total"],
            p["regular"],
            misses,
            rules
        ))

        if not p["current_member"]:

            p["eligible"] = False
            p["status"] = "NOT IN RECORDED ROSTER"

        elif issues:

            p["eligible"] = False
            p["status"] = "DATA REVIEW REQUIRED"

        if tag in (rules.get("excluded") or {}):

            # What it would have been stays in the private evidence.
            p["status_without_exclusion"] = p["status"]
            p["eligible"] = False
            p["status"] = "EXCLUDED FROM THIS GIVEAWAY"

    return {
        "month": month,
        "rules": rules,
        "roster_observed": observed,
        "wars": wars,
        "issues": issues,
        "players": list(players.values())
    }
