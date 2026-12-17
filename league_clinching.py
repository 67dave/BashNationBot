"""League-wide mathematical clinching intelligence."""

import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent

DATABASES = [
    ROOT / "data/clan.db",
    ROOT / "data/special/bash_cwl.db",
]

FAMILY = {
    "#YOURCLANTAG": "BashNation",
    "#FAMILYCLAN_2": "Mad RaM",
    "#FAMILYCLAN_3": "I Hawks",
    "#FAMILYCLAN_4": "The Shadow Gate",
    "#FAMILYCLAN_5": "Bash CWL",
}

EASTERN = ZoneInfo("America/New_York")


def time_value(value):
    try:
        return datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )
    except ValueError:
        return datetime.strptime(
            value, "%Y%m%dT%H%M%S.%fZ"
        ).replace(tzinfo=timezone.utc)


def assess(team, enemy, size, allowance=1):
    members = team["members"]
    targets = enemy["members"]

    if len(members) != size or len(targets) != size:
        raise ValueError("Incomplete roster")

    best = {m["tag"]: 0 for m in targets}

    if len(best) != size:
        raise ValueError("Duplicate defender tags")

    if len({m["tag"] for m in members}) != size:
        raise ValueError("Duplicate attacker tags")

    used = 0

    for member in members:
        attacks = member.get("attacks", [])

        if len(attacks) > allowance:
            raise ValueError("Attack allowance exceeded")

        for attack in attacks:
            tag = attack["defenderTag"]
            stars = int(attack["stars"])

            if tag not in best or not 0 <= stars <= 3:
                raise ValueError("Invalid attack")

            best[tag] = max(best[tag], stars)
            used += 1

    score = int(team["stars"])

    if score != sum(best.values()):
        raise ValueError("Score reconciliation failed")

    if "attacks" in team and team["attacks"] != used:
        raise ValueError("Attack count mismatch")

    remaining = size * allowance - used

    deficits = sorted(
        (3 - stars for stars in best.values()),
        reverse=True
    )

    ceiling = score + sum(deficits[:remaining])

    return score, remaining, ceiling


def clinched(a, b):
    if a[0] > b[2]:
        return 0
    if b[0] > a[2]:
        return 1
    return None


def clinching_result(a, b, da=None, db=None):
    winner = clinched(a, b)

    if winner is not None:
        return winner, "STARS"

    if da is not None and db is not None:

        if (
            a[1] == 0
            and a[0] >= b[2]
            and da["current"] > db["ceiling"] + 0.000001
        ):
            return 0, "DESTRUCTION"

        if (
            b[1] == 0
            and b[0] >= a[2]
            and db["current"] > da["ceiling"] + 0.000001
        ):
            return 1, "DESTRUCTION"

    return None, None


def collect():
    now = datetime.now(timezone.utc)
    season = now.astimezone(EASTERN).strftime("%Y-%m")

    lines = [
        "===== BNSN | LEAGUE-WIDE CLINCHING =====",
        "Mathematical star and destruction clinching.",
        "Secured bonuses are NOT official awards.",
        "Effective standings include secured bonuses.",
        "Destruction clinches require a secured star floor.",
        "No additional API calls.",
    ]

    def out(*args):
        lines.append(" ".join(map(str, args)))

    for path in DATABASES:
        if not path.is_file():
            out("WARNING: Archive unavailable:", path.name)
            continue

        with sqlite3.connect(
            path.as_uri() + "?mode=ro", uri=True
        ) as db:
            db.row_factory = sqlite3.Row

            groups = db.execute(
                """SELECT group_id, raw_json
                   FROM family_groups
                   WHERE season LIKE ?""",
                (season + "%",)
            ).fetchall()

            for group in groups:
                data = json.loads(group["raw_json"])

                names = {
                    c["tag"]: c["name"]
                    for c in data.get("clans", [])
                }

                labels = [
                    FAMILY[tag] for tag in names
                    if tag in FAMILY
                ]

                if not labels:
                    continue

                out()
                out("=" * 65)
                out("LEAGUE:", ", ".join(labels))

                totals = defaultdict(
                    lambda: {
                        "official": 0,
                        "live": 0,
                        "secured": 0,
                    }
                )

                for tag in names:
                    totals[tag]

                expected = {
                    tag
                    for rnd in data.get("rounds", [])
                    for tag in rnd.get("warTags", [])
                    if tag != "#0"
                }

                rows = db.execute(
                    """SELECT * FROM family_wars
                       WHERE group_id = ?
                       AND season LIKE ?
                       ORDER BY round_number, war_tag""",
                    (group["group_id"], season + "%")
                ).fetchall()

                archived = {r["war_tag"] for r in rows}

                issues = len(expected - archived)
                stale = 0
                secured_wars = 0
                live_wars = 0

                for row in rows:
                    war = json.loads(row["raw_json"])

                    if row["state"] == "preparation":
                        continue

                    try:
                        a = war["clan"]
                        b = war["opponent"]

                        if (
                            a["tag"] not in names
                            or b["tag"] not in names
                            or a["tag"] == b["tag"]
                        ):
                            raise ValueError("Invalid teams")

                        size = int(war["teamSize"])
                        allowance = int(
                            war.get("attacksPerMember", 1)
                        )

                        av = assess(a, b, size, allowance)
                        bv = assess(b, a, size, allowance)

                        ad = float(a["destructionPercentage"])
                        bd = float(b["destructionPercentage"])

                        if row["state"] == "warEnded":
                            totals[a["tag"]]["official"] += av[0]
                            totals[b["tag"]]["official"] += bv[0]

                            if (av[0], ad) > (bv[0], bd):
                                totals[a["tag"]]["official"] += 10
                            elif (bv[0], bd) > (av[0], ad):
                                totals[b["tag"]]["official"] += 10

                            continue

                        if row["state"] != "inWar":
                            raise ValueError("Unknown state")

                        live_wars += 1

                        totals[a["tag"]]["live"] += av[0]
                        totals[b["tag"]]["live"] += bv[0]

                        observed = time_value(row["observed_at"])
                        ends = time_value(row["end_time"])

                        checked_at = datetime.now(timezone.utc)
                        age = (checked_at - observed).total_seconds()

                        fresh = 0 <= age <= 900 and ends > checked_at

                        out()
                        out(
                            f"R{row['round_number']} | "
                            f"{a['name']} {av[0]} - "
                            f"{bv[0]} {b['name']}"
                        )
                        out(f"Destruction: {ad:.2f}% - {bd:.2f}%")
                        out("Remaining attacks:", av[1], "-", bv[1])
                        out("Maximum battle stars:", av[2], "-", bv[2])
                        out("Observed:", observed.astimezone(EASTERN))
                        out("Ends:", ends.astimezone(EASTERN))

                        if not fresh:
                            stale += 1
                            out("STATUS: STALE / FINAL RESULT PENDING")
                            out("Secured bonus withheld pending refresh.")
                            continue

                        winner, reason = clinching_result(
                            av, bv
                        )

                        if winner is None:
                            try:
                                import destruction_intelligence as di

                                da = di.assess(
                                    a, b, size, allowance
                                )

                                dbv = di.assess(
                                    b, a, size, allowance
                                )

                                winner, reason = clinching_result(
                                    av, bv, da, dbv
                                )

                            except Exception as exc:
                                out(
                                    "WARNING: Destruction validation failed:",
                                    row["war_tag"],
                                    type(exc).__name__
                                )


                        if winner is not None:
                            team = (a, b)[winner]
                            totals[team["tag"]]["secured"] += 10
                            secured_wars += 1

                            if reason == "STARS":
                                out("STATUS: CLINCHED -", team["name"])
                            else:
                                out(
                                    "STATUS: CLINCHED ON DESTRUCTION -",
                                    team["name"]
                                )

                            out("Clinching basis:", reason)
                            out("Secured victory bonus: +10")
                            out("Awaiting official finalization.")
                        else:
                            out("STATUS: NOT YET CLINCHED")

                    except Exception as exc:
                        issues += 1
                        out(
                            "WARNING: War validation failed:",
                            row["war_tag"],
                            type(exc).__name__
                        )

                out()
                out("Live wars:", live_wars)
                out("Clinched live wars:", secured_wars)
                out("Stale live wars:", stale)
                out("Archive or validation issues:", issues)

                out()
                out("EFFECTIVE LEAGUE STANDINGS")
                out("Provisional; not official game standings.")

                if issues:
                    out("WARNING: Incomplete or invalid archive.")
                    out("Standings withheld pending verification.")
                    continue

                if stale:
                    out("WARNING: Includes stale battle scores.")

                ranked = sorted(
                    totals.items(),
                    key=lambda item: -sum(item[1].values())
                )

                previous = None
                rank = 0

                for position, (tag, points) in enumerate(
                    ranked, 1
                ):
                    effective = sum(points.values())

                    if effective != previous:
                        rank = position

                    previous = effective

                    out(
                        f"{rank}. {names[tag]} | "
                        f"Official: {points['official']} | "
                        f"Live: {points['live']} | "
                        f"Secured bonus: {points['secured']} | "
                        f"Effective: {effective}"
                    )

    out()
    out("===== LEAGUE-WIDE CLINCHING COMPLETE =====")
    return "\n".join(lines)


if __name__ == "__main__":
    print(collect())
