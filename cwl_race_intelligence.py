"""BNSN promotion, championship and relegation intelligence."""

import json
import argparse
from collections import defaultdict
from itertools import combinations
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
                live_bonus = {}
                secured_bonus = {}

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

                        if state == "inWar":
                            import league_clinching as lc

                            av = lc.assess(a, b, size)
                            bv = lc.assess(b, a, size)

                            checked = datetime.now(timezone.utc)

                            age = (
                                checked
                                - atl.timestamp(row["observed_at"])
                            ).total_seconds()

                            fresh = (
                                0 <= age <= 900
                                and atl.timestamp(war["endTime"])
                                > checked
                            )

                            if fresh:
                                winner = lc.clinched(av, bv)

                                if winner is not None:
                                    winning_team = (a, b)[winner]
                                    wt = winning_team["tag"]

                                    secured_bonus[wt] = (
                                        secured_bonus.get(wt, 0) + 10
                                    )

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
                                live_bonus[
                                    (own["tag"], enemy["tag"])
                                ] = bonus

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

                    t["secured_bonus"] = secured_bonus.get(tag, 0)

                    t["current"] = (
                        t["final"] + t["live"]
                        + t["secured_bonus"]
                    )

                    t["live_extra"] -= t["secured_bonus"]
                    t["bonus_ceiling"] -= t["secured_bonus"]

                    assert t["live_extra"] >= 0
                    assert t["bonus_ceiling"] >= 0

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
                    "live_bonus": live_bonus,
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


def joint_guarantee(teams, target, places, live_bonus):
    rivals = [tag for tag in teams if tag != target]

    if len(rivals) < places:
        return 0, []

    strongest = -1
    limiting = []

    for group in combinations(rivals, places):
        total = sum(
            teams[tag]["maximum"] for tag in group
        )

        shared = 0

        for a, b in combinations(group, 2):
            if b in teams[a]["completed_opponents"]:
                continue

            ab = live_bonus.get((a, b), 10)
            ba = live_bonus.get((b, a), 10)

            if ab == ba == 10:
                total -= 10
                shared += 1

        ceiling = min(
            min(teams[t]["maximum"] for t in group),
            total // places
        )

        if ceiling > strongest:
            strongest = ceiling
            limiting = [(group, shared)]
        elif ceiling == strongest:
            limiting.append((group, shared))

    return strongest + 1, limiting


def joint_report(r, tag, places, label):
    teams = r["teams"]
    own = teams[tag]

    threshold, limiting = joint_guarantee(
        teams, tag, places, r["live_bonus"]
    )

    lines = [
        label,
        f"Joint sufficient guarantee threshold: {threshold}",
        f"Our maximum season points: {own['maximum']}"
    ]

    if own["current"] >= threshold:
        lines.append("GUARANTEED ON CURRENT POINTS")

    elif own["maximum"] < threshold:
        lines.append(
            "Guarantee threshold exceeds our maximum; "
            "favorable rival results may still qualify us."
        )

    else:
        required = threshold - own["current"]

        lines.append(
            f"Additional league points needed: {required}"
        )

        future = own["remaining"] - own["live_count"]

        bonus_capacity = (
            own["bonus_ceiling"] + 10 * future
        )

        battle_capacity = (
            own["maximum"] - own["current"]
            - bonus_capacity
        )

        for wins in range(bonus_capacity // 10 + 1):
            stars = max(0, required - 10 * wins)

            if stars <= battle_capacity:
                lines.append(
                    f"  {wins} wins + {stars} "
                    "additional battle stars"
                )

        lines.append(
            "Scoring combinations are capacity bounds, "
            "not proven attainable paths."
        )

    for group, shared in limiting[:5]:
        lines.append(
            "Limiting rivals: "
            + ", ".join(teams[t]["name"] for t in group)
            + f" | Shared unresolved bonuses: {shared}"
        )

    return lines


def conditional_victory_report(r, tag, places, label):
    """Guarantee bounds conditional on winning unfinished wars."""

    teams = r["teams"]
    own = teams[tag]

    rivals = [
        t for t in teams
        if t != tag
        and t not in own["completed_opponents"]
    ]

    lines = [label]

    for count in range(1, len(rivals) + 1):

        scenarios = []

        for defeated in combinations(rivals, count):

            adjusted = {
                t: dict(data)
                for t, data in teams.items()
            }

            bonuses = dict(r["live_bonus"])
            feasible = True

            for rival in defeated:

                own_bonus = bonuses.get((tag, rival), 10)
                rival_bonus = bonuses.get((rival, tag), 10)

                if own_bonus == 0:
                    feasible = False
                    break

                adjusted[rival]["maximum"] -= rival_bonus

                bonuses[(rival, tag)] = 0

            if not feasible:
                continue

            threshold, limiting = joint_guarantee(
                adjusted, tag, places, bonuses
            )

            scenarios.append(
                (threshold, defeated)
            )

        if not scenarios:
            continue

        best = min(x[0] for x in scenarios)

        lines.append(
            f"Conditional on {count} selected "
            f"unfinished war victories:"
        )

        for threshold, defeated in scenarios:

            if threshold != best:
                continue

            lines.append(
                "  Defeat: " + ", ".join(
                    teams[t]["name"] for t in defeated
                )
            )

            lines.append(
                f"  Sufficient final points: {threshold}"
            )

            if threshold <= own["maximum"]:
                lines.append(
                    "  Within our season scoring ceiling."
                )
            else:
                lines.append(
                    "  Above our season scoring ceiling; "
                    "additional favorable results needed."
                )

    lines.append(
        "Victory conditions and scoring capacity "
        "are not proof of joint attainability."
    )

    return lines


def rival_results_report(r, tag, places, label):
    teams = r["teams"]

    adjusted = {
        t: dict(data)
        for t, data in teams.items()
    }

    bonuses = dict(r["live_bonus"])

    rivals = [t for t in teams if t != tag]

    own = teams[tag]

    for rival in rivals:

        if rival in own["completed_opponents"]:
            continue

        if bonuses.get((tag, rival), 10) == 0:
            return [
                label,
                "Winning every unfinished war is "
                "excluded by current star bounds."
            ]

        denied = bonuses.get((rival, tag), 10)

        adjusted[rival]["maximum"] -= denied

        bonuses[(rival, tag)] = 0

    baseline, limiting = joint_guarantee(
        adjusted, tag, places, bonuses
    )

    lines = [
        label,
        "Assumption: We win every unfinished war.",
        f"Conditional guarantee threshold: {baseline}",
        f"Our maximum season points: {own['maximum']}",
        "Remaining guarantee gap: "
        + str(max(0, baseline - own["maximum"]))
    ]

    candidates = []

    for a, b in combinations(rivals, 2):

        if b in teams[a]["completed_opponents"]:
            continue

        ab = bonuses.get((a, b), 10)
        ba = bonuses.get((b, a), 10)

        for result in ("A", "B", "DRAW"):

            if result == "A" and not ab:
                continue

            if result == "B" and not ba:
                continue

            if result == "DRAW" and not (ab and ba):
                continue

            test = {
                t: dict(data)
                for t, data in adjusted.items()
            }

            test_bonus = dict(bonuses)

            if result != "A":
                test[a]["maximum"] -= ab
                test_bonus[(a, b)] = 0

            if result != "B":
                test[b]["maximum"] -= ba
                test_bonus[(b, a)] = 0

            threshold, _ = joint_guarantee(
                test, tag, places, test_bonus
            )

            improvement = baseline - threshold

            if improvement <= 0:
                continue

            if result == "A":
                description = teams[a]["name"] + " wins"
            elif result == "B":
                description = teams[b]["name"] + " wins"
            else:
                description = "Draw"

            candidates.append((
                improvement,
                threshold,
                teams[a]["name"],
                teams[b]["name"],
                description
            ))

    candidates.sort(
        key=lambda x: (-x[0], x[1], x[2], x[3])
    )

    for gain, threshold, a, b, result in candidates[:8]:

        lines.append(
            f"  {a} vs {b} | {result}"
        )

        lines.append(
            f"  Revised guarantee: {threshold} "
            f"| Improvement: {gain} points"
        )

        if threshold <= own["maximum"]:
            lines.append(
                "  Guarantee enters our scoring capacity."
            )

    if not candidates:
        lines.append(
            "No individual rival bonus outcome "
            "reduces this guarantee threshold."
        )

    lines.append(
        "Bonus-only scenario bounds; battle-star losses "
        "and joint attainability are not yet modeled."
    )

    return lines


def critical_rival_limits(r, tag, places, label):
    teams = r["teams"]
    own = teams[tag]

    adjusted = {
        t: dict(data)
        for t, data in teams.items()
    }

    bonuses = dict(r["live_bonus"])

    rivals = [t for t in teams if t != tag]

    for rival in rivals:
        if rival in own["completed_opponents"]:
            continue

        if bonuses.get((tag, rival), 10) == 0:
            return [
                label,
                "Winning all unfinished wars "
                "is excluded by current bounds."
            ]

        adjusted[rival]["maximum"] -= (
            bonuses.get((rival, tag), 10)
        )

        bonuses[(rival, tag)] = 0

    baseline, limiting = joint_guarantee(
        adjusted, tag, places, bonuses
    )

    target = own["maximum"]

    lines = [
        label,
        "Assumption: Win every unfinished war.",
        f"Our maximum season points: {target}",
        f"Conditional guarantee threshold: {baseline}",
        f"Remaining guarantee gap: {max(0, baseline-target)}"
    ]

    if baseline <= target:
        lines.append(
            "No additional rival scoring reductions "
            "required at our maximum."
        )
        return lines

    candidates = []

    for rival in rivals:

        ceiling = adjusted[rival]["maximum"]
        minimum = adjusted[rival]["current"]

        capacity = max(0, ceiling-minimum)

        if capacity == 0:
            continue

        test = {
            t: dict(data)
            for t, data in adjusted.items()
        }

        test[rival]["maximum"] = minimum

        threshold, _ = joint_guarantee(
            test, tag, places, bonuses
        )

        if threshold > target:
            continue

        lo, hi = 1, capacity

        while lo < hi:
            mid = (lo+hi)//2

            test[rival]["maximum"] = ceiling-mid

            threshold, _ = joint_guarantee(
                test, tag, places, bonuses
            )

            if threshold <= target:
                hi = mid
            else:
                lo = mid+1

        candidates.append(
            (lo, rival, ceiling-lo)
        )

    candidates.sort()

    for reduction, rival, limit in candidates:

        lines.append(
            teams[rival]["name"]
            + f" | Required ceiling reduction: {reduction}"
        )

        lines.append(
            f"  Sufficient rival final-point limit: {limit}"
        )

        lines.append(
            "  Additional league points allowed: "
            + str(max(0, limit-teams[rival]["current"]))
        )

    if not candidates:
        lines.append(
            "No single rival ceiling reduction "
            "establishes a sufficient guarantee."
        )

        lines.append(
            "Combined rival scoring limits required."
        )

    lines.append(
        "League-point limits include victory bonuses. "
        "These are sufficient conditional bounds, "
        "not necessary qualification requirements."
    )

    return lines


def render(results):
    lines = [
        "===== BNSN | CWL ROAD TO GLORY =====",
        "Promotion, championship and survival intelligence.",
        "Live stars are provisional; current points include secured star-based victory bonuses.",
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

            out()
            out("JOINT SEASON QUALIFICATION BOUNDS")

            if any(t["stale_live"] for t in teams.values()):
                out("WARNING: Joint bounds withheld pending refresh.")
            else:
                for line in joint_report(
                    r, tag, promotion, "PRIMARY TARGET"
                ):
                    out(line)

                if promotion > 1:
                    out()
                    for line in joint_report(
                        r, tag, 1, "FIRST PLACE"
                    ):
                        out(line)

                if demotion:
                    out()
                    for line in joint_report(
                        r, tag, safe_rank, "RELEGATION SAFETY"
                    ):
                        out(line)

            out(
                "Joint bounds include exclusive victory "
                "bonuses; league ties remain conservative."
            )

            out()
            out("CONDITIONAL SEASON VICTORY PATHS")

            if any(t["stale_live"] for t in teams.values()):
                out(
                    "WARNING: Conditional paths withheld "
                    "pending refresh."
                )
            else:
                for line in conditional_victory_report(
                    r, tag, promotion, "PRIMARY TARGET"
                ):
                    out(line)

                if demotion:
                    out()
                    for line in conditional_victory_report(
                        r, tag, safe_rank, "RELEGATION SAFETY"
                    ):
                        out(line)

            out()
            out("RIVAL RESULTS WATCH")

            if any(t["stale_live"] for t in teams.values()):
                out(
                    "WARNING: Rival results watch withheld "
                    "pending refresh."
                )
            else:
                for line in rival_results_report(
                    r, tag, promotion, "PRIMARY TARGET"
                ):
                    out(line)

                if demotion:
                    out()
                    for line in rival_results_report(
                        r, tag, safe_rank, "RELEGATION SAFETY"
                    ):
                        out(line)

            out()
            out("SECURED LIVE SEASON POINTS")
            out(
                "Finalized league points:",
                teams[tag]["final"]
            )
            out(
                "Current live battle stars:",
                teams[tag]["live"]
            )
            out(
                "Secured live victory bonuses:",
                teams[tag]["secured_bonus"]
            )
            out(
                "Provisional season minimum:",
                teams[tag]["current"]
            )
            out(
                "Maximum season points:",
                teams[tag]["maximum"]
            )

            out()
            out("CRITICAL SEASON RIVAL SCORING LIMITS")

            if any(t["stale_live"] for t in teams.values()):
                out(
                    "WARNING: Rival scoring limits "
                    "withheld pending refresh."
                )
            else:
                for line in critical_rival_limits(
                    r, tag, promotion, "PRIMARY TARGET"
                ):
                    out(line)

                if promotion > 1:
                    out()
                    for line in critical_rival_limits(
                        r, tag, 1, "FIRST PLACE"
                    ):
                        out(line)

                if demotion:
                    out()
                    for line in critical_rival_limits(
                        r, tag, safe_rank, "RELEGATION SAFETY"
                    ):
                        out(line)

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
