"""BNSN live CWL opponent threat intelligence."""

import json

from datetime import datetime, timezone
from contextlib import closing

import around_the_league as atl


def remaining(team):

    return [
        member
        for member in team["members"]
        if not member.get("attacks")
    ]


def ceiling(team, opponent, attacks, unused):

    best = {}

    for attack in attacks.values():

        if attack["clan_tag"] != team["tag"]:
            continue

        target = attack["target_tag"]

        best[target] = max(
            best.get(target, 0),
            attack["stars"]
        )

    gains = sorted([
        3 - best.get(member["tag"], 0)
        for member in opponent["members"]
    ], reverse=True)

    return team["stars"] + sum(
        gains[:unused]
    )


def outlook(own, enemy, own_max, enemy_max):

    if own > enemy_max:
        return "VICTORY SECURED ON STARS"

    if enemy > own_max:
        return "OPPONENT VICTORY SECURED ON STARS"

    if own > enemy:
        return "LEADING - VICTORY NOT SECURED"

    if own < enemy:
        return "TRAILING - RECOVERY POSSIBLE"

    return "STARS TIED - RESULT UNDECIDED"


def assess(row, report, now=None):

    now = now or datetime.now(timezone.utc)

    war = json.loads(row["raw_json"])

    if war["state"] != "inWar":
        raise ValueError("War is not live")

    observed = atl.timestamp(row["observed_at"])
    end = atl.timestamp(war["endTime"])

    age = (now-observed).total_seconds()

    if not 0 <= age <= 900:
        raise ValueError("Stale observation")

    if end <= now:
        raise ValueError("Scheduled deadline passed")

    attacks = atl.extract(war)

    own = war["clan"]
    enemy = war["opponent"]

    if enemy["tag"] in report["family"]:
        own, enemy = enemy, own

    if own["tag"] not in report["family"]:
        return None

    own_left = remaining(own)
    enemy_left = remaining(enemy)

    own_max = ceiling(
        own, enemy, attacks, len(own_left)
    )

    enemy_max = ceiling(
        enemy, own, attacks, len(enemy_left)
    )

    needed = max(
        0, enemy_max-own["stars"]+1
    )

    threats = []

    for member in enemy_left:

        key = (enemy["tag"], member["tag"])

        history = report["players"].get(key)
        timing = report["timing_players"].get(key)

        count = history["attacks"] if history else 0
        triples = history["triples"] if history else 0

        threats.append({
            "name": member["name"],
            "tag": member["tag"],
            "th": member["townhallLevel"],
            "attacks": count,
            "triples": triples,
            "missed": history["missed"] if history else 0,
            "average_stars": (
                history["stars"]/count
                if count else None
            ),
            "higher_triples": (
                history["higher_triples"]
                if history else 0
            ),
            "late": (
                atl.late_count(timing)
                if timing else 0
            ),
            "timing_total": (
                timing["attacks"] if timing else 0
            ),
            "timing_unknown": (
                timing["timing"]["unknown"]
                if timing else 0
            )
        })

    threats.sort(key=lambda p: (
        -p["triples"],
        -p["late"],
        p["tag"]
    ))

    return {
        "clan": own["name"],
        "clan_tag": own["tag"],
        "enemy": enemy["name"],
        "enemy_tag": enemy["tag"],
        "round": row["round_number"],
        "war_tag": row["war_tag"],
        "observed": observed.isoformat(),
        "end": end.isoformat(),
        "minutes_left": int(
            (end-now).total_seconds()//60
        ),
        "stars": own["stars"],
        "enemy_stars": enemy["stars"],
        "destruction": own["destructionPercentage"],
        "enemy_destruction": enemy["destructionPercentage"],
        "maximum": own_max,
        "enemy_maximum": enemy_max,
        "remaining": len(own_left),
        "enemy_remaining": len(enemy_left),
        "own_attackers": own_left,
        "threats": threats,
        "outlook": outlook(
            own["stars"],
            enemy["stars"],
            own_max,
            enemy_max
        ),
        "stars_needed": (
            needed
            if needed == 0
            or own_max > enemy_max
            else None
        )
    }


def collect(reports=None):

    if reports is None:
        reports = atl.collect()

    results = []
    issues = []

    now = datetime.now(timezone.utc)

    with closing(atl.connect()) as db:

        for report in reports:

            rows = db.execute("""
                SELECT *
                FROM family_wars
                WHERE group_id=?
                  AND substr(season,1,7)=?
                  AND state='inWar'
                ORDER BY round_number
            """, (
                report["group_id"],
                report["season"]
            )).fetchall()

            for row in rows:

                try:

                    war = json.loads(row["raw_json"])

                    tags = {
                        war["clan"]["tag"],
                        war["opponent"]["tag"]
                    }

                    if not tags.intersection(
                        report["family"]
                    ):
                        continue

                    result = assess(row, report, now)

                    if result:
                        results.append(result)

                except Exception as exc:

                    issues.append(
                        f"{row['war_tag']}: {exc}"
                    )

    return results, issues


def render(results, issues=None):

    lines = []

    def out(*items):
        lines.append(" ".join(map(str, items)))

    out("===== BNSN | LIVE THREAT INTELLIGENCE =====")
    out("Provisional live observations.")
    out("Star ceilings are upper bounds, not predictions.")
    out("Destruction may decide tied scores.")

    for r in results:

        out("\n" + "="*65)

        out(
            r["clan"], "vs", r["enemy"],
            "| Round", r["round"]
        )

        out("Observed UTC:", r["observed"])
        out("Scheduled end UTC:", r["end"])
        out("Minutes remaining:", r["minutes_left"])

        out(
            "Current score:",
            r["stars"], "-", r["enemy_stars"]
        )

        out(
            "Destruction:",
            f"{r['destruction']:.2f}%",
            "-",
            f"{r['enemy_destruction']:.2f}%"
        )

        out(
            "Remaining attacks:",
            r["remaining"], "-", r["enemy_remaining"]
        )

        out(
            "Maximum possible stars:",
            r["maximum"], "-", r["enemy_maximum"]
        )

        out("OUTLOOK:", r["outlook"])

        out(
            "New stars needed to guarantee victory:",
            r["stars_needed"]
            if r["stars_needed"] is not None
            else "Not achievable on stars alone"
        )

        out("\nOUR REMAINING ATTACKERS")

        for member in r["own_attackers"]:

            out(
                member["name"],
                "|", f"TH{member['townhallLevel']}"
            )

        if not r["own_attackers"]:
            out("None.")

        out("\nENEMY REMAINING ATTACKERS")

        for p in r["threats"]:

            out(
                p["name"],
                "|", f"TH{p['th']}",
                "|", (
                    f"{p['triples']}/{p['attacks']} triples"
                    if p["attacks"]
                    else "No finalized offensive evidence"
                ),
                "|", p["higher_triples"], "higher-TH triples",
                "|", p["late"], "confirmed late attacks",
                "|", p["timing_unknown"],
                "unknown timing windows"
            )

            if (
                p["attacks"] >= 2
                and p["triples"] == p["attacks"]
                and p["missed"] == 0
            ):
                out("WATCH: Perfect historical record.")

            if p["late"] >= 2:
                out("WATCH: Emerging repeat late attacker.")

        if not r["threats"]:
            out("No enemy attacks remaining.")

    if not results:
        out("No verified current family wars available.")

    for issue in issues or []:
        out("ASSESSMENT WITHHELD:", issue)

    out("\n===== LIVE THREAT INTELLIGENCE COMPLETE =====")

    return "\n".join(lines)


if __name__ == "__main__":

    results, issues = collect()
    print(render(results, issues))
