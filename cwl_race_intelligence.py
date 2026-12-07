"""BNSN promotion, championship and relegation intelligence."""

import json
import argparse
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import around_the_league as atl

ROOT = Path(__file__).resolve().parent

CLANS = {
    "#YOURCLANTAG": ("BashNation", "Master III", 2, 2),
    "#9YL08J2J": ("Mad RaM", "Champion I", 1, 2),
    "#YGURGL90": ("I Hawks", "Champion I", 1, 2),
    "#89RCGLJG": ("The Shadow Gate", "Master II", 2, 2),
    "#2CUVRG8Q0": ("Bash CWL", "Crystal I", 2, 2),
}


def collect(season=None):
    season = season or datetime.now(
        atl.EASTERN
    ).strftime("%Y-%m")

    import sqlite3

    results = []

    sources = [
        ROOT / "data/clan.db",
        ROOT / "data/special/bash_cwl.db",
    ]

    for path in sources:
        if not path.exists():
            continue

        with closing(sqlite3.connect(
            path.as_uri() + "?mode=ro",
            uri=True,
            timeout=15
        )) as db:

            db.row_factory = sqlite3.Row

            groups = db.execute("""
                SELECT * FROM family_groups
                WHERE substr(season,1,7)=?
            """, (season,)).fetchall()

            for group in groups:
                raw = json.loads(group["raw_json"])

                names = {
                    c["tag"]: c["name"]
                    for c in raw["clans"]
                }

                tracked = [
                    tag for tag in names if tag in CLANS
                ]

                if not tracked:
                    continue

                rounds = len(raw["rounds"])

                expected = {
                    tag
                    for rnd in raw["rounds"]
                    for tag in rnd.get("warTags", [])
                    if tag != "#0"
                }

                rows = db.execute("""
                    SELECT * FROM family_wars
                    WHERE group_id=?
                    AND substr(season,1,7)=?
                """, (
                    group["group_id"], season
                )).fetchall()

                issues = []

                missing = expected - {
                    row["war_tag"] for row in rows
                }

                if missing:
                    issues.append(
                        f"{len(missing)} released wars missing"
                    )

                if rounds != len(names)-1:
                    issues.append("Unexpected round count")

                teams = {
                    tag: {
                        "name": name,
                        "final": 0,
                        "live": 0,
                        "wins": 0,
                        "played": 0,
                        "live_count": 0,
                        "live_extra": 0,
                        "destruction": 0,
                        "battle_stars": 0,
                        "conceded": 0,
                        "stale_live": 0,
                        "bonus_ceiling": 0,
                        "opponents": [],
                        "completed_opponents": set()
                    }
                    for tag, name in names.items()
                }

                sizes = set()
                pairs = set()

                for row in rows:
                    try:
                        war = json.loads(row["raw_json"])
                        a = war["clan"]
                        b = war["opponent"]
                        state = war["state"]

                        assert state == row["state"]
                        assert a["tag"] != b["tag"]
                        assert a["tag"] in names
                        assert b["tag"] in names
                        assert row["war_tag"] in expected

                        size = war["teamSize"]
                        assert size > 0
                        sizes.add(size)

                        pair = frozenset(
                            (a["tag"], b["tag"])
                        )

                        assert pair not in pairs
                        pairs.add(pair)

                        assert state in (
                            "preparation", "inWar", "warEnded"
                        )

                        if state != "preparation":
                            attacks = atl.extract(war)

                        for own, enemy in ((a,b),(b,a)):
                            t = teams[own["tag"]]

                            if state == "warEnded":
                                won = (
                                    own["stars"],
                                    own["destructionPercentage"]
                                ) > (
                                    enemy["stars"],
                                    enemy["destructionPercentage"]
                                )

                                t["played"] += 1
                                t["wins"] += int(won)
                                t["battle_stars"] += own["stars"]
                                t["conceded"] += enemy["stars"]
                                t["final"] += (
                                    own["stars"] + 10*int(won)
                                )

                                t["destruction"] += own[
                                    "destructionPercentage"
                                ]

                                t["completed_opponents"].add(
                                    enemy["tag"]
                                )

                            elif state == "inWar":
                                t["live_count"] += 1
                                t["live"] += own["stars"]

                                best = {}

                                for attack in attacks.values():
                                    if attack["clan_tag"] != own["tag"]:
                                        continue

                                    target = attack["target_tag"]

                                    best[target] = max(
                                        best.get(target, 0),
                                        attack["stars"]
                                    )

                                remaining = size-own["attacks"]

                                gains = sorted([
                                    3-best.get(m["tag"], 0)
                                    for m in enemy["members"]
                                ], reverse=True)

                                possible_gain = sum(
                                    gains[:remaining]
                                )

                                bonus = 10 if (
                                    own["stars"] + possible_gain
                                    >= enemy["stars"]
                                ) else 0

                                t["live_extra"] += (
                                    possible_gain + bonus
                                )

                                t["bonus_ceiling"] += bonus

                                age = (
                                    datetime.now(timezone.utc)
                                    - atl.timestamp(row["observed_at"])
                                ).total_seconds()

                                if not 0 <= age <= 900:
                                    t["stale_live"] += 1

                                if atl.timestamp(war["endTime"]) <= (
                                    datetime.now(timezone.utc)
                                ):
                                    t["stale_live"] += 1

                            if state != "warEnded":
                                t["opponents"].append((
                                    row["round_number"],
                                    enemy["name"],
                                    state,
                                    war["endTime"]
                                ))

                    except Exception as exc:
                        issues.append(
                            f"{row['war_tag']}: "
                            f"{type(exc).__name__} {exc}"
                        )

                if len(sizes) != 1:
                    issues.append("War size not verified")

                if issues:
                    results.append({
                        "tracked": tracked,
                        "season": season,
                        "issues": issues
                    })
                    continue

                size = next(iter(sizes))
                maximum_per_war = 3*size+10

                for tag, t in teams.items():
                    future = (
                        rounds-t["played"]-t["live_count"]
                    )

                    if future < 0:
                        issues.append(
                            "Inconsistent war count: " + tag
                        )
                        break

                    t["remaining"] = rounds-t["played"]

                    t["current"] = t["final"]+t["live"]

                    t["maximum"] = (
                        t["current"]
                        + t["live_extra"]
                        + future*maximum_per_war
                    )

                    t["projection"] = None

                    if t["played"]:
                        average = t["final"]/t["played"]

                        t["projection"] = round(min(
                            t["maximum"],
                            max(
                                t["current"],
                                t["final"]
                                + average*t["remaining"]
                            )
                        ))

                    t["unresolved_opponents"] = [
                        names[other]
                        for other in names
                        if other != tag
                        and other not in t["completed_opponents"]
                    ]

                for tag, t in teams.items():
                    t["adjusted_projection"] = None

                    if not t["played"]:
                        continue

                    own_average = (
                        t["battle_stars"]/t["played"]
                    )

                    win_rate = t["wins"]/t["played"]
                    estimate = t["final"]

                    for other, rival in teams.items():
                        if other == tag:
                            continue

                        if other in t["completed_opponents"]:
                            continue

                        conceded = (
                            rival["conceded"]/rival["played"]
                            if rival["played"]
                            else own_average
                        )

                        expected_stars = min(
                            3*size,
                            (own_average+conceded)/2
                        )

                        estimate += (
                            expected_stars + 10*win_rate
                        )

                    t["adjusted_projection"] = round(
                        min(
                            t["maximum"],
                            max(t["current"], estimate)
                        )
                    )

                results.append({
                    "tracked": tracked,
                    "season": season,
                    "teams": teams,
                    "rounds": rounds,
                    "size": size,
                    "issues": issues
                })

    return results


def rank_bounds(teams, tag):
    own = teams[tag]

    best = 1 + sum(
        t["current"] > own["maximum"]
        for k,t in teams.items()
        if k != tag
    )

    worst = 1 + sum(
        t["maximum"] >= own["current"]
        for k,t in teams.items()
        if k != tag
    )

    return best, worst


def render(results):
    lines = [
        "===== BNSN | CWL ROAD TO GLORY =====",
        "Promotion, championship and survival intelligence.",
        "Live stars are provisional; bonuses finalized only.",
        "Rank bounds are conservative, not exact simulations.",
        "Open rank bounds do not prove a feasible outcome.",
        "Live observations may change before publication.",
        "Projections use finalized average points per war.",
        "Projections are not probabilities.",
        "League thresholds: November 2026 configuration."
    ]

    def out(*args):
        lines.append(" ".join(map(str,args)))

    for r in results:
        for tag in r["tracked"]:
            name, league, promotion, demotion = CLANS[tag]

            out("\n" + "="*65)
            out(name, "|", league)
            out("Season:", r["season"])

            if r["issues"]:
                out("ANALYSIS WITHHELD: DATA INCOMPLETE")

                for issue in r["issues"]:
                    out("REVIEW:", issue)

                continue

            teams = r["teams"]
            own = teams[tag]

            ranked = sorted(
                teams.items(),
                key=lambda item: -item[1]["current"]
            )

            rank = 1+sum(
                t["current"] > own["current"]
                for k,t in teams.items()
                if k != tag
            )

            best, worst = rank_bounds(teams, tag)

            # In a shortened group, empty bottom
            # positions absorb relegation slots.
            demotion = max(
                0, demotion-(8-len(teams))
            )

            safe_rank = len(teams)-demotion

            out("Current provisional rank:", rank)
            out("Group size:", len(teams))
            out("War size:", r["size"])
            out("Total rounds:", r["rounds"])
            out("Completed wars:", own["played"])
            out("Unfinished wars:", own["remaining"])
            out("Finalized league stars:", own["final"])
            out("Live battle stars:", own["live"])
            out("Current combined points:", own["current"])
            out("Maximum possible points:", own["maximum"])
            out("Pace projection:", own["projection"])
            out(
                "Opponent-adjusted projection:",
                own["adjusted_projection"]
            )

            if any(t["stale_live"] for t in teams.values()):
                out(
                    "CAUTION: Some live observations are "
                    "stale or awaiting final confirmation."
                )

            projected = own["adjusted_projection"]

            if projected is not None:
                available = [
                    t["adjusted_projection"]
                    for k,t in teams.items()
                    if k != tag
                    and t["adjusted_projection"] is not None
                ]

                if len(available) == len(teams)-1:
                    out(
                        "Opponent-adjusted projected rank:",
                        1+sum(p > projected for p in available)
                    )

            out(
                "Conservative finishing rank range:",
                best, "to", worst
            )

            target = (
                "CHAMPIONSHIP"
                if league == "Champion I"
                else "PROMOTION"
            )

            out("Target:", target)
            out("Qualifying places:", promotion)

            if worst <= promotion:
                out("TARGET STATUS: CLINCHED ON POINTS")
            elif best > promotion:
                out("TARGET STATUS: MATHEMATICALLY ELIMINATED")
            else:
                out("TARGET STATUS: NOT ELIMINATED BY CURRENT BOUNDS")

            if not demotion:
                out("RELEGATION: NO DEMOTION SLOTS")
            elif worst <= safe_rank:
                out("RELEGATION: MATHEMATICALLY SAFE")
            elif best > safe_rank:
                out("RELEGATION: UNAVOIDABLE ON POINTS")
            else:
                out("RELEGATION: NOT YET MATHEMATICALLY SAFE")

            boundary = ranked[promotion-1][1]["current"]
            leader = ranked[0][1]["current"]

            out(
                "Points behind promotion boundary:",
                max(0,boundary-own["current"])
            )

            out(
                "Points behind leader:",
                leader-own["current"]
            )

            rivals = sorted([
                t["maximum"]
                for k,t in teams.items()
                if k != tag
            ], reverse=True)

            if len(rivals) >= promotion:
                guarantee = rivals[promotion-1]+1

                out(
                    "Points needed to guarantee target "
                    "against independent rival ceilings:",
                    guarantee
                )

                if guarantee > own["maximum"]:
                    out(
                        "A guaranteed finish using this "
                        "conservative test is not achievable; "
                        "rival results may matter."
                    )

            if demotion:
                safety_boundary = ranked[safe_rank-1][1]["current"]

                out(
                    "Points above/below safety boundary:",
                    own["current"]-safety_boundary
                )

            if len(rivals) >= promotion:
                out("\nCONSERVATIVE QUALIFICATION PATH")

                required = max(
                    0, guarantee-own["current"]
                )

                future = (
                    own["remaining"]-own["live_count"]
                )

                available_bonus = (
                    own["bonus_ceiling"] + 10*future
                )

                battle_capacity = (
                    own["maximum"]
                    - own["current"]
                    - available_bonus
                )

                minimum_wins = max(
                    0,
                    (required-battle_capacity+9)//10
                )

                if guarantee <= own["maximum"]:
                    out("Additional points needed:", required)
                    out(
                        "Minimum possible wins required:",
                        minimum_wins
                    )

                    for wins in range(
                        minimum_wins,
                        available_bonus//10+1
                    ):
                        stars = max(0, required-10*wins)

                        if stars <= battle_capacity:
                            out(
                                wins, "wins +",
                                stars, "additional battle stars"
                            )

                    out(
                        "Necessary scoring combinations; "
                        "not guaranteed jointly attainable."
                    )
                else:
                    out(
                        "Qualification depends on rival "
                        "results under independent ceilings."
                    )

            out("\nREMAINING SCHEDULE INTELLIGENCE")

            for other, rival in teams.items():
                if other == tag:
                    continue

                if other in own["completed_opponents"]:
                    continue

                position = 1+sum(
                    t["current"] > rival["current"]
                    for t in teams.values()
                )

                average = (
                    rival["battle_stars"]/rival["played"]
                    if rival["played"] else None
                )

                out(
                    rival["name"],
                    "| Current rank:", position,
                    "| Average battle stars:",
                    round(average, 2)
                    if average is not None else "Unknown",
                    "| Wins:", rival["wins"],
                    "/", rival["played"]
                )

            out("\nPROVISIONAL GROUP STANDINGS")

            for k,t in ranked:
                out(
                    t["name"],
                    "| Final:", t["final"],
                    "| Live:", t["live"],
                    "| Combined:", t["current"],
                    "| Maximum:", t["maximum"],
                    "| Projection:", t["projection"],
                    "| Adjusted:", t["adjusted_projection"]
                )

            out("\nKNOWN UNFINISHED MATCHUPS")

            for rnd, opponent, state, end in sorted(
                own["opponents"]
            ):
                out(
                    "Round", rnd, "|", opponent,
                    "|", state, "| End:", end
                )

            out("\nALL REMAINING OPPONENTS")

            for opponent in own["unresolved_opponents"]:
                out(opponent)

    out("\n===== CWL RACE INTELLIGENCE COMPLETE =====")

    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--season", default=None)
    args = parser.parse_args()
    print(render(collect(args.season)))
