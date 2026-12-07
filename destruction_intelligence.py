"""Conservative CWL destruction bounds."""

from math import isclose


def assess(team, enemy, size, allowance=1):
    if len(team["members"]) != size:
        raise ValueError("Incomplete attacking roster")

    best = {
        m["tag"]: (0, 0)
        for m in enemy["members"]
    }

    if len(best) != size:
        raise ValueError("Incomplete defending roster")

    used = 0

    for member in team["members"]:
        attacks = member.get("attacks", [])

        if len(attacks) > allowance:
            raise ValueError("Attack allowance exceeded")

        for attack in attacks:
            tag = attack["defenderTag"]
            stars = attack["stars"]
            damage = attack["destructionPercentage"]

            if tag not in best:
                raise ValueError("Unknown defender")

            if not 0 <= stars <= 3 or not 0 <= damage <= 100:
                raise ValueError("Invalid attack result")

            best[tag] = max(best[tag], (stars, damage))
            used += 1

    remaining = size * allowance - used

    if remaining < 0:
        raise ValueError("Invalid attack count")

    if team.get("attacks", used) != used:
        raise ValueError("Attack count mismatch")

    if sum(v[0] for v in best.values()) != team["stars"]:
        raise ValueError("Star reconciliation failed")

    current = sum(v[1] for v in best.values()) / size

    if not isclose(
        current,
        team["destructionPercentage"],
        abs_tol=0.001
    ):
        raise ValueError("Destruction reconciliation failed")

    deficits = sorted(
        (100 - v[1] for v in best.values()),
        reverse=True
    )

    ceiling = min(
        100,
        current + sum(deficits[:remaining]) / size
    )

    # A replacement attack may improve stars while
    # reducing the selected attack's destruction.
    # Allow the largest possible reductions first.
    reductions = sorted(
        (
            damage if stars == 0
            else max(0, damage - 50) if stars == 1
            else 0
            for stars, damage in best.values()
        ),
        reverse=True
    )

    floor = max(
        0,
        current - sum(reductions[:remaining]) / size
    )

    return {
        "current": current,
        "floor": floor,
        "ceiling": ceiling,
        "remaining": remaining
    }


def compare(a, b, tolerance=0.000001):
    if a.get("floor", 0) > b["ceiling"] + tolerance:
        return "A SECURED DESTRUCTION ADVANTAGE"

    if b.get("floor", 0) > a["ceiling"] + tolerance:
        return "B SECURED DESTRUCTION ADVANTAGE"

    return "DESTRUCTION ADVANTAGE UNDECIDED"


def report():
    import sqlite3
    import json
    import league_clinching as lc

    from datetime import datetime, timezone
    from contextlib import closing

    season = datetime.now(
        lc.EASTERN
    ).strftime("%Y-%m")

    print("===== BNSN | DESTRUCTION INTELLIGENCE =====")

    for path in lc.DATABASES:
        with closing(sqlite3.connect(
            path.as_uri() + "?mode=ro",
            uri=True
        )) as db:

            db.row_factory = sqlite3.Row

            for g in db.execute("""
                SELECT * FROM family_groups
                WHERE substr(season,1,7)=?
            """, (season,)):

                raw = json.loads(g["raw_json"])

                tracked = [
                    c for c in raw["clans"]
                    if c["tag"] in lc.FAMILY
                ]

                if not tracked:
                    continue

                print()
                print("LEAGUE:", ", ".join(
                    c["name"] for c in tracked
                ))

                for row in db.execute("""
                    SELECT * FROM family_wars
                    WHERE group_id=?
                    AND substr(season,1,7)=?
                    AND state='inWar'
                """, (g["group_id"], season)):

                    try:
                        now = datetime.now(timezone.utc)

                        age = (
                            now -
                            lc.time_value(row["observed_at"])
                        ).total_seconds()

                        if not 0 <= age <= 900:
                            raise ValueError("Stale observation")

                        if lc.time_value(row["end_time"]) <= now:
                            raise ValueError("Awaiting final result")

                        w = json.loads(row["raw_json"])

                        a = w["clan"]
                        b = w["opponent"]

                        size = w["teamSize"]
                        allowance = w.get("attacksPerMember", 1)

                        av = assess(a,b,size,allowance)
                        bv = assess(b,a,size,allowance)

                        print()
                        print(
                            "R" + str(row["round_number"]),
                            "|", a["name"], "vs", b["name"]
                        )

                        for team, result in ((a,av),(b,bv)):
                            print(
                                team["name"],
                                "| Current:", round(result["current"],4),
                                "| Ceiling:", round(result["ceiling"],4),
                                "| Remaining:", result["remaining"]
                            )

                        print(compare(av,bv))

                    except Exception as exc:
                        print(
                            "WARNING:", row["war_tag"],
                            "|", str(exc)
                        )

    print()
    print("===== DESTRUCTION INTELLIGENCE COMPLETE =====")


if __name__ == "__main__":
    report()
