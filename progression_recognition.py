"""Combined hero progression and CWL recognition intelligence."""

import argparse
import json
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone
from statistics import mean
from zoneinfo import ZoneInfo

import hero_progression as hp
import story_radar as radar

VERSION = "0.19M-B4"
UTC = timezone.utc
EASTERN = ZoneInfo("America/New_York")


def verify_team(team, attacks):

    if len(attacks) != team.get("attacks"):
        return False

    best = {}

    for attack in attacks:

        target = attack["target_tag"]
        stars = attack["stars"]

        if stars not in (0, 1, 2, 3):
            return False

        best[target] = max(
            best.get(target, 0),
            stars,
        )

    return sum(best.values()) == team.get("stars")


def schedule(db, clan_tag, season):

    matches = []

    for row in db.execute("""
        SELECT * FROM family_groups
        WHERE substr(season,1,7)=?
    """, (season,)):

        raw = json.loads(row["raw_json"])

        tags = [
            c["tag"]
            for c in raw.get("clans", [])
        ]

        if clan_tag in tags:
            matches.append((row, raw, tags))

    if len(matches) != 1:
        return {
            "verified": False,
            "reason": "Missing or ambiguous group",
        }

    row, raw, tags = matches[0]
    rounds = raw.get("rounds", [])

    if (
        len(tags) < 2
        or len(tags) != len(set(tags))
        or len(rounds) != len(tags) - 1
    ):
        return {
            "verified": False,
            "reason": "Unexpected group structure",
        }

    expected = {}
    all_tags = set()
    placeholders = 0

    for number, rnd in enumerate(rounds, 1):

        slots = rnd.get("warTags", [])

        for tag in slots:

            if not tag or tag == "#0":
                placeholders += 1
                continue

            if tag in all_tags:
                return {
                    "verified": False,
                    "reason": "Duplicate scheduled war",
                }

            all_tags.add(tag)
            expected[tag] = number

    return {
        "verified": True,
        "group_id": row["group_id"],
        "group_size": len(tags),
        "expected_rounds": len(rounds),
        "group_state": raw.get("state"),
        "scheduled_tags": expected,
        "placeholders": placeholders,
    }


def full_participation(attacks, coverage):

    schedule_data = coverage["schedule"]

    if not schedule_data["verified"]:
        return False

    expected = schedule_data["expected_rounds"]

    if schedule_data["placeholders"]:
        return False

    if coverage["rejected"] or coverage["live"]:
        return False

    if len(coverage["verified"]) != expected:
        return False

    rounds = set(range(1, expected + 1))

    if set(coverage["verified_rounds"]) != rounds:
        return False

    if len(attacks) != expected:
        return False

    if {a["round"] for a in attacks} != rounds:
        return False

    return {
        a["war"] for a in attacks
    } == set(coverage["verified"])


def collect_performance(season):

    results = {}
    coverage = []
    warnings = []

    for tag, name, path in radar.CLANS:

        players = defaultdict(list)
        verified = []
        verified_rounds = []
        rejected = []
        live = []
        seen = set()

        try:

            with closing(radar.connect(path)) as db:

                db.execute("BEGIN")
                schedule_data = schedule(db, tag, season)

                rows = db.execute("""
                    SELECT *
                    FROM family_wars
                    WHERE substr(season, 1, 7)=?
                    ORDER BY round_number, observed_at
                """, (season,)).fetchall()

            for row in rows:

                war = json.loads(row["raw_json"])

                own = war["clan"]
                enemy = war["opponent"]

                if own["tag"] != tag:
                    own, enemy = enemy, own

                if own["tag"] != tag:
                    continue

                war_tag = row["war_tag"]

                if schedule_data["verified"]:

                    if (
                        row["group_id"]
                        != schedule_data["group_id"]
                        or schedule_data["scheduled_tags"].get(
                            war_tag
                        ) != row["round_number"]
                    ):
                        rejected.append(war_tag)
                        continue

                if war_tag in seen:
                    continue

                seen.add(war_tag)

                if row["state"] != "warEnded":

                    if row["state"] == "inWar":
                        live.append(war_tag)

                    continue

                attacks = radar.extract(
                    own, enemy, row
                )

                incoming = radar.extract(
                    enemy, own, row
                )

                if (
                    war.get("state") != "warEnded"
                    or not verify_team(own, attacks)
                    or not verify_team(enemy, incoming)
                ):

                    rejected.append(war_tag)
                    continue

                orders = [
                    a["order"]
                    for a in attacks + incoming
                ]

                if len(orders) != len(set(orders)):

                    rejected.append(war_tag)
                    continue

                verified.append(war_tag)
                verified_rounds.append(row["round_number"])

                for attack in attacks:

                    players[attack["tag"]].append(
                        attack
                    )

        except (
            OSError, ValueError, KeyError,
            TypeError, radar.sqlite3.Error
        ) as exc:

            warnings.append(
                f"{name}: performance unavailable "
                f"({type(exc).__name__})"
            )

            continue

        coverage.append({
            "clan": tag,
            "name": name,
            "verified": verified,
            "verified_rounds": verified_rounds,
            "schedule": schedule_data,
            "rejected": rejected,
            "live": live,
        })

        for player_tag, attacks in players.items():

            results[(tag, player_tag)] = attacks

    return {
        "season": season,
        "players": results,
        "coverage": coverage,
        "warnings": warnings,
    }


def summarize(attacks):

    higher = [
        a for a in attacks
        if a["gap"] is not None and a["gap"] > 0
    ]

    triples = sum(
        a["stars"] == 3 for a in attacks
    )

    return {
        "attacks": len(attacks),
        "stars": sum(a["stars"] for a in attacks),
        "triples": triples,
        "triple_rate": (
            100 * triples / len(attacks)
            if attacks else None
        ),
        "destruction": (
            mean(a["destruction"] for a in attacks)
            if attacks else None
        ),
        "higher_attempts": len(higher),
        "higher_triples": sum(
            a["stars"] == 3 for a in higher
        ),
        "rounds": sorted({
            a["round"] for a in attacks
            if isinstance(a["round"], int)
        }),
    }


def month_window(season, now):

    start = datetime.strptime(
        season, "%Y-%m"
    ).replace(tzinfo=EASTERN)

    if start.month == 12:

        finish = start.replace(
            year=start.year + 1, month=1
        )

    else:

        finish = start.replace(
            month=start.month + 1
        )

    return (
        start.astimezone(UTC),
        min(
            now,
            finish.astimezone(UTC)
            - timedelta(microseconds=1)
        ),
    )


def collect(
    season=None,
    start=None,
    end=None,
    scope="Monthly",
):

    now = datetime.now(UTC)

    reference = end or now

    season = season or reference.astimezone(
        EASTERN
    ).strftime("%Y-%m")

    month_begin, month_end = month_window(
        season, now
    )

    start = start if start is not None else month_begin
    end = end if end is not None else month_end

    if start.utcoffset() is None or end.utcoffset() is None:
        raise ValueError("Reporting timestamps require timezones")

    if start > end or end > now:
        raise ValueError("Invalid reporting interval")

    progression = hp.collect(start, end)
    performance = collect_performance(season)

    candidates = {}

    for player in progression["players"]:

        tag = player["tag"]

        candidate = candidates.setdefault(tag, {
            "tag": tag,
            "name": player["name"],
            "clans": set(),
            "home_levels": 0,
            "builder_levels": 0,
            "home_heroes": 0,
            "progression": [],
            "performances": [],
        })

        candidate["clans"].update(
            player["clans"]
        )

        candidate["progression"].append(
            player
        )

        if player["village"] == "Home Village":

            candidate["home_levels"] = (
                player["levels_gained"]
            )

            candidate["home_heroes"] = (
                player["heroes_upgraded"]
            )

        elif player["village"] == "Builder Base":

            candidate["builder_levels"] = (
                player["levels_gained"]
            )

    coverage_by_clan = {
        c["clan"]: c
        for c in performance["coverage"]
    }

    for (clan, tag), attacks in (
        performance["players"].items()
    ):

        if tag not in candidates:
            continue

        candidates[tag]["performances"].append({
            "clan": clan,
            "statistics": summarize(attacks),
            "full_participation": full_participation(
                attacks, coverage_by_clan[clan]
            ),
            "schedule": coverage_by_clan[clan]["schedule"],
            "attacks": attacks,
        })

    ranked = sorted(
        candidates.values(),
        key=lambda p: (
            -p["home_levels"],
            -p["home_heroes"],
            -p["builder_levels"],
            p["name"].casefold(),
            p["tag"],
        )
    )

    return {
        "season": season,
        "start": start,
        "end": end,
        "scope": scope,
        "candidates": ranked,
        "progression": progression,
        "performance": performance,
    }


def render(
    season=None,
    start=None,
    end=None,
    scope="Monthly",
):

    report = collect(
        season, start, end, scope
    )

    lines = [
        "===== HERO PROGRESSION AND CWL PERFORMANCE =====",
        f"Engine version: {VERSION}",
        f"CWL season: {report['season']}",
        f"Progression start: {hp.local(report['start'])}",
        f"Progression end: {hp.local(report['end'])}",
        "",
        f"Hero progression scope: {report['scope']}",
        "Hero gains use observed reporting-period data.",
        "CWL performance scope: entire selected season.",
        "War statistics use the latest available archived records.",
        "Earlier CWL attacks are context, not necessarily new activity.",
        "Period candidates are not necessarily newly recognized players.",
        "War statistics include verified finalized CWL wars.",
        "Live wars are excluded from performance totals.",
        "Attack stars are not necessarily new scoreboard stars.",
        "Hero gains do not prove improved attack performance.",
        "Coverage differs between clans and collectors.",
        "Candidates are not awarded honors.",
        "",
        "FINALIZED WAR COVERAGE",
    ]

    for clan in report["performance"]["coverage"]:

        lines.append(
            f"{clan['name']} {clan['clan']} | "
            f"Verified finalized: {len(clan['verified'])} | "
            f"Rejected: {len(clan['rejected'])} | "
            f"Live excluded: {len(clan['live'])}"
        )

        schedule_data = clan["schedule"]

        if schedule_data["verified"]:

            lines.append(
                f"  Group size: {schedule_data['group_size']} | "
                f"Expected rounds: {schedule_data['expected_rounds']} | "
                f"Group state: {schedule_data['group_state']}"
            )

        else:

            lines.append(
                "  Schedule unverified: "
                + schedule_data["reason"]
            )

        for war in clan["rejected"]:
            lines.append(
                "WARNING: Unverified war: " + war
            )

    for warning in (
        report["performance"]["warnings"]
        + report["progression"]["warnings"]
    ):

        lines.append("WARNING: " + warning)

    lines.extend([
        "",
        f"Progression candidates: "
        f"{len(report['candidates'])}",
    ])

    for p in report["candidates"]:

        lines.extend([
            "",
            f"{p['name']} {p['tag']}",
            "Upgrade observation clans: "
            + ", ".join(
                hp.CLANS.get(c, c)
                for c in sorted(p["clans"])
            ),
            f"Home Village hero levels: +{p['home_levels']}",
            f"Different Home Village heroes: "
            f"{p['home_heroes']}",
            f"Builder Base hero levels: "
            f"+{p['builder_levels']}",
        ])

        if p["home_levels"] >= 2:

            lines.append(
                "CANDIDATE: MULTIPLE HERO LEVEL GAINS"
            )

        if p["home_heroes"] >= 2:

            lines.append(
                "CANDIDATE: MULTIPLE HEROES UPGRADED"
            )

        for progression in p["progression"]:

            for hero, levels in sorted(
                progression["heroes"].items()
            ):

                lines.append(
                    f"  {progression['village']} | "
                    f"{hero}: +{len(levels)} | "
                    "Reached: "
                    + ",".join(
                        map(str, sorted(levels))
                    )
                )

            if progression["boundary_gains"]:

                lines.append(
                    "  Uncertain period attribution: "
                    + str(progression["boundary_gains"])
                    + " levels"
                )

        if not p["performances"]:

            lines.append(
                "No matching verified finalized "
                "CWL attack records."
            )

        for performance in p["performances"]:

            s = performance["statistics"]

            lines.extend([
                "",
                "CWL clan: "
                + hp.CLANS.get(
                    performance["clan"],
                    performance["clan"]
                ),
                f"Attacks: {s['attacks']}",
                f"Attack stars: {s['stars']}",
                f"Triples: {s['triples']}",
                f"Triple rate: {s['triple_rate']:.1f}%",
                f"Average destruction: "
                f"{s['destruction']:.2f}%",
                f"Higher TH triples: "
                f"{s['higher_triples']}/"
                f"{s['higher_attempts']}",
                "Rounds with recorded attacks: "
                + ",".join(map(str, s["rounds"])),
            ])

            if (
                p["home_levels"] > 0
                and s["attacks"] >= 3
                and s["triples"] == s["attacks"]
            ):

                lines.append(
                    "CANDIDATE: PERFECT OBSERVED "
                    "PERFORMANCE AND HERO PROGRESSION"
                )

            if (
                p["home_levels"] > 0
                and s["higher_triples"] > 0
            ):

                lines.append(
                    "CANDIDATE: HIGHER TH TRIPLES "
                    "AND HERO PROGRESSION"
                )

            if performance["full_participation"]:

                expected = performance["schedule"]["expected_rounds"]

                lines.append(
                    f"FULL-SEASON ATTACK PARTICIPATION: "
                    f"{s['attacks']}/{expected}"
                )

                if s["triples"] == expected:

                    lines.append(
                        f"CANDIDATE: PERFECT CWL SEASON: "
                        f"{expected}/{expected} triples"
                    )

            for a in performance["attacks"]:

                lines.append(
                    f"  R{a['round']} | "
                    f"TH{a['th']} vs "
                    f"TH{a['target_th']} | "
                    f"{a['stars']} stars | "
                    f"{a['destruction']}% | "
                    f"War: {a['war']}"
                )

    lines.append(
        "\n===== END OF COMBINED PROGRESSION RECOGNITION ====="
    )

    return "\n".join(lines)


if __name__ == "__main__":

    parser = argparse.ArgumentParser()
    parser.add_argument("--season")
    args = parser.parse_args()

    print(render(args.season))
