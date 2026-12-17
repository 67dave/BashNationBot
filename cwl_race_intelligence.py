"""BNSN promotion, championship and relegation intelligence."""

import json
import argparse
from collections import defaultdict
from itertools import combinations
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import around_the_league as atl
import cwl_rule_provider as rule_provider

ROOT = Path(__file__).resolve().parent

CLANS = {
    "#YOURCLANTAG": ("BashNation", "Master III", 2, 2),
    "#FAMILYCLAN_2": ("Mad RaM", "Champion I", 1, 2),
    "#FAMILYCLAN_3": ("I Hawks", "Champion I", 1, 2),
    "#FAMILYCLAN_4": ("The Shadow Gate", "Master II", 2, 2),
    "#FAMILYCLAN_5": ("Bash CWL", "Crystal I", 2, 2),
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

            # Consistent read snapshot for this database.
            db.execute("BEGIN")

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

                observations = []

                for source_row in rows:
                    source_war = json.loads(
                        source_row["raw_json"]
                    )

                    observations.append({
                        "war_tag": source_row["war_tag"],
                        "round": source_row["round_number"],
                        "state": source_row["state"],
                        "observed_at": source_row["observed_at"],
                        "start_time": source_war.get("startTime"),
                        "end_time": source_war.get("endTime")
                    })

                source_evidence = {
                    "group_id": group["group_id"],
                    "database": str(path.relative_to(ROOT)),
                    "group_observed_at": group["observed_at"],
                    "expected_released_wars": len(expected),
                    "archived_wars": len(rows),
                    "war_observations": observations
                }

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

                                t.setdefault(
                                    "war_capacity", {}
                                )[enemy["tag"]] = {
                                    "round": row["round_number"],
                                    "state": "inWar",
                                    "minimum": own["stars"],
                                    "maximum": own["stars"] + possible_gain,
                                    "bonus": bonus
                                }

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

                            if state == "preparation":
                                t.setdefault(
                                    "war_capacity", {}
                                )[enemy["tag"]] = {
                                    "round": row["round_number"],
                                    "state": "preparation",
                                    "minimum": 0,
                                    "maximum": 3 * size,
                                    "bonus": 10
                                }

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
                        "source_evidence": source_evidence,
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
                    "source_evidence": source_evidence,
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


def joint_guarantee(
    teams, target, places, live_bonus, caps=None
):
    caps = caps or {}
    rivals = [t for t in teams if t != target]

    if len(rivals) < places:
        return 0, []

    def effective(t):
        maximum = teams[t]["maximum"]
        return min(maximum, caps.get(t, maximum))

    strongest = -1
    limiting = []

    for group in combinations(rivals, places):

        raw_total = sum(
            teams[t]["maximum"] for t in group
        )

        capped_total = sum(
            effective(t) for t in group
        )

        shared = 0

        for a, b in combinations(group, 2):

            if b in teams[a]["completed_opponents"]:
                continue

            ab = live_bonus.get((a, b), 10)
            ba = live_bonus.get((b, a), 10)

            if ab == ba == 10:
                shared += 1

        total = min(
            capped_total,
            raw_total - 10 * shared
        )

        ceiling = min(
            min(effective(t) for t in group),
            total // places
        )

        if ceiling > strongest:
            strongest = ceiling
            limiting = [(group, shared)]

        elif ceiling == strongest:
            limiting.append((group, shared))

    return strongest + 1, limiting



# BNSN v0.19K-B
def report_objective_status(r, tag, places):
    from cwl_qualification import objective
    return objective(r, tag, places)["status"]


def resolved_objective_message(r, tag, places, label):
    status = report_objective_status(r, tag, places)

    messages = {
        "CLINCHED": (
            "Objective mathematically secured. "
            "No additional qualification scenarios required."
        ),
        "ELIMINATED": (
            "Objective mathematically eliminated. "
            "No remaining qualification paths."
        ),
        "UNVERIFIED": (
            "Qualification scenarios withheld pending "
            "validated data."
        ),
        "NOT_APPLICABLE": (
            "Objective does not apply."
        ),
    }

    if status in messages:
        return [label, messages[status]]

    return None


def joint_report(r, tag, places, label):

    resolved = resolved_objective_message(r, tag, places, label)
    if resolved is not None:
        return resolved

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

    resolved = resolved_objective_message(r, tag, places, label)
    if resolved is not None:
        return resolved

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

    resolved = resolved_objective_message(r, tag, places, label)
    if resolved is not None:
        return resolved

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

    resolved = resolved_objective_message(r, tag, places, label)
    if resolved is not None:
        return resolved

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

        threshold, _ = joint_guarantee(
            adjusted, tag, places, bonuses,
            caps={rival: minimum}
        )

        if threshold > target:
            continue

        lo, hi = 1, capacity

        while lo < hi:
            mid = (lo+hi)//2

            threshold, _ = joint_guarantee(
                adjusted, tag, places, bonuses,
                caps={rival: ceiling-mid}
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


def combined_rival_watch(r, tag, places, label):

    resolved = resolved_objective_message(r, tag, places, label)
    if resolved is not None:
        return resolved

    teams = r["teams"]
    own = teams[tag]

    adjusted = {
        t: dict(data)
        for t, data in teams.items()
    }

    bonuses = dict(r["live_bonus"])
    rivals = [t for t in teams if t != tag]

    assumed_wins = []
    excluded_wins = []

    for rival in rivals:

        if rival in own["completed_opponents"]:
            continue

        if bonuses.get((tag, rival), 10) == 0:
            excluded_wins.append(teams[rival]["name"])
            continue

        assumed_wins.append(teams[rival]["name"])

        adjusted[rival]["maximum"] -= (
            bonuses.get((rival, tag), 10)
        )

        bonuses[(rival, tag)] = 0

    baseline, _ = joint_guarantee(
        adjusted, tag, places, bonuses
    )

    target = own["maximum"]

    lines = [
        label,
        "Assumed victories: "
        + (", ".join(assumed_wins) or "None"),
        "Victories excluded by star bounds: "
        + (", ".join(excluded_wins) or "None"),
        f"Maximum season points: {target}",
        f"Conditional guarantee threshold: {baseline}"
    ]

    events = []

    for a, b in combinations(rivals, 2):

        if b in teams[a]["completed_opponents"]:
            continue

        ab = bonuses.get((a, b), 10)
        ba = bonuses.get((b, a), 10)

        if not (ab and ba):
            continue

        events.extend([
            (a, b, "A"),
            (a, b, "B"),
            (a, b, "DRAW")
        ])

    def describe(event):
        a, b, result = event

        winner = (
            teams[a]["name"] + " wins"
            if result == "A"
            else teams[b]["name"] + " wins"
            if result == "B"
            else "Draw"
        )

        return (
            teams[a]["name"] + " vs "
            + teams[b]["name"] + " | " + winner
        )

    def evaluate(selected):
        test = {
            t: dict(data)
            for t, data in adjusted.items()
        }

        test_bonus = dict(bonuses)
        used = set()

        for a, b, result in selected:

            pair = frozenset((a, b))

            if pair in used:
                return None

            used.add(pair)

            if result != "A":
                test[a]["maximum"] -= (
                    test_bonus.get((a, b), 10)
                )
                test_bonus[(a, b)] = 0

            if result != "B":
                test[b]["maximum"] -= (
                    test_bonus.get((b, a), 10)
                )
                test_bonus[(b, a)] = 0

        if any(
            t["maximum"] < t["current"]
            for t in test.values()
        ):
            return None

        threshold, _ = joint_guarantee(
            test, tag, places, test_bonus
        )

        return threshold

    for count in (1, 2):

        candidates = []

        for selected in combinations(events, count):

            threshold = evaluate(selected)

            if threshold is None:
                continue

            if threshold >= baseline:
                continue

            candidates.append((
                threshold,
                tuple(describe(e) for e in selected)
            ))

        candidates.sort()

        lines.append(
            f"BEST {count}-RESULT SCENARIOS"
        )

        for threshold, descriptions in candidates[:5]:

            for description in descriptions:
                lines.append("  " + description)

            lines.append(
                f"  Revised guarantee: {threshold}"
                f" | Improvement: {baseline-threshold}"
            )

            lines.append(
                "  Remaining guarantee gap: "
                + str(max(0, threshold-target))
            )

        if not candidates:
            lines.append(
                "  No improving combination identified."
            )

    lines.append(
        "Conditional bonus-only bounds; "
        "hypothetical outcomes are not proven attainable."
    )

    return lines


def allocate_war_targets(wars, required):

    minimum = sum(w["minimum"] for w in wars)
    maximum = sum(w["maximum"] for w in wars)

    if required > maximum:
        return None

    targets = [w["minimum"] for w in wars]

    while sum(targets) < required:
        available = [
            i for i, w in enumerate(wars)
            if targets[i] < w["maximum"]
        ]

        i = min(available, key=lambda i: targets[i])
        targets[i] += 1

    return [
        {
            "minimum_required": max(
                w["minimum"],
                required - (maximum - w["maximum"])
            ),
            "balanced_target": targets[i],
            "maximum": w["maximum"]
        }
        for i, w in enumerate(wars)
    ]


def individual_war_targets(r, tag, places, label):

    resolved = resolved_objective_message(r, tag, places, label)
    if resolved is not None:
        return resolved


    teams = r["teams"]
    own = teams[tag]

    adjusted = {
        t: dict(data)
        for t, data in teams.items()
    }

    bonuses = dict(r["live_bonus"])
    wars = []

    for rival in teams:

        if rival == tag:
            continue

        if rival in own["completed_opponents"]:
            continue

        w = dict(own.get(
            "war_capacity", {}
        ).get(rival, {
            "round": None,
            "state": "unreleased",
            "minimum": 0,
            "maximum": 3 * r["size"],
            "bonus": 10
        }))

        w["name"] = teams[rival]["name"]
        wars.append(w)

        if w["bonus"]:
            adjusted[rival]["maximum"] -= (
                bonuses.get((rival, tag), 10)
            )
            bonuses[(rival, tag)] = 0

    wars.sort(key=lambda w: (
        w["round"] is None,
        w["round"] or 0,
        w["name"]
    ))

    threshold, _ = joint_guarantee(
        adjusted, tag, places, bonuses
    )

    assumed_bonus = sum(w["bonus"] for w in wars)

    capacity = (
        own["final"] + assumed_bonus
        + sum(w["maximum"] for w in wars)
    )

    lines = [
        label,
        "Assumption: Win every unfinished war "
        "where a victory is not excluded by star bounds.",
        f"Finalized season points: {own['final']}",
        f"Assumed remaining victory bonuses: {assumed_bonus}",
        f"Conditional guarantee threshold: {threshold}",
        f"Maximum season points: {capacity}"
    ]

    if capacity != own["maximum"]:
        return lines + [
            "WARNING: Individual war capacity "
            "does not reconcile with season ceiling."
        ]

    for w in wars:
        rnd = w["round"]
        prefix = f"Round {rnd}" if rnd else "Unreleased round"

        lines.append(
            f"{prefix} | {w['name']}"
            f" | {w['state']}"
            f" | Battle stars: {w['minimum']}-{w['maximum']}"
            f" | Available bonus: {w['bonus']}"
        )

    required = max(
        0, threshold-own["final"]-assumed_bonus
    )

    allocations = allocate_war_targets(wars, required)

    if allocations is None:
        lines.append(
            f"Guarantee exceeds scoring capacity "
            f"by {threshold-capacity} league points."
        )
        lines.append(
            "A lower conditional threshold or favorable "
            "rival scoring is needed for this guarantee."
        )
    else:
        lines.append(
            f"Required remaining battle stars: {required}"
        )

        for w, a in zip(wars, allocations):
            lines.append(
                f"  {w['name']}"
                f" | Minimum required: {a['minimum_required']}"
                f" | Balanced target: {a['balanced_target']}"
                f" | Maximum: {a['maximum']}"
            )

        lines.append(
            "Balanced targets are one arithmetic allocation."
        )

    lines.append(
        "Conditional scoring bounds, not predictions "
        "or proof that all assumed victories are attainable."
    )

    return lines


def render(results):
    lines = [
        "===== BNSN | CWL ROAD TO GLORY =====",
        "Promotion, championship and survival intelligence.",
        "Live stars are provisional; current points include secured star-based victory bonuses.",
        "SCORING BASIS: EFFECTIVE LEAGUE POINTS",
        "Effective points include finalized points, live stars and secured live bonuses.",
        "Not historical completed-round standings.",
        "For round-end ranks, use FINALIZED ROUND STANDINGS.",
        "Rank bounds are conservative, not exact simulations.",
        "Open rank bounds do not prove a feasible outcome.",
        "Live observations may change before publication.",
        "Projections use finalized average points per war.",
        "Projections are not probabilities.",
        "League thresholds: season-specific registry and rules; unknown assignments withheld."
    ]

    def out(*args):
        lines.append(" ".join(map(str,args)))

    for r in results:
        for tag in r["tracked"]:
            name = CLANS[tag][0]
            info = rule_provider.resolve(r["season"], tag, len(r.get("teams", {})))
            league = info["league"] or "UNVERIFIED"
            rules = info["rules"]

            out("\n" + "="*65)
            out(name, "|", league)
            out("Season:", r["season"])

            if r["issues"]:
                out("ANALYSIS WITHHELD: DATA INCOMPLETE")

                for issue in r["issues"]:
                    out("REVIEW:", issue)

                continue

            if rules is None:
                out("QUALIFICATION WITHHELD:", info.get("reason"))
                continue
            promotion = rules["promotion_slots"] or 1
            demotion = rules["relegation_slots"]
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
                if not rules["promotion_slots"]
                else "PROMOTION"
            )

            out("Target:", target)
            out("Qualifying places:", promotion)

            primary_status = report_objective_status(
                r, tag, promotion
            )

            if primary_status == "CLINCHED":
                out("TARGET STATUS: CLINCHED ON POINTS")
            elif primary_status == "ELIMINATED":
                out("TARGET STATUS: MATHEMATICALLY ELIMINATED")
            elif primary_status == "UNVERIFIED":
                out("TARGET STATUS: UNVERIFIED")
            else:
                out("TARGET STATUS: NOT ELIMINATED BY CURRENT BOUNDS")

            safety_status = (
                report_objective_status(r, tag, safe_rank)
                if demotion else "NOT_APPLICABLE"
            )

            if not demotion:
                out("RELEGATION: NO DEMOTION SLOTS")
            elif safety_status == "CLINCHED":
                out("RELEGATION: MATHEMATICALLY SAFE")
            elif safety_status == "ELIMINATED":
                out("RELEGATION: UNAVOIDABLE ON POINTS")
            elif safety_status == "UNVERIFIED":
                out("RELEGATION: UNVERIFIED")
            else:
                out("RELEGATION: NOT YET MATHEMATICALLY SAFE")

            boundary = ranked[promotion-1][1]["current"]
            leader = ranked[0][1]["current"]

            out(
                "Stars behind primary target boundary:",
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

                if (
                    primary_status == "CONTENDING"
                    and guarantee > own["maximum"]
                ):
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

            if primary_status != "CONTENDING":
                out("\nCONSERVATIVE QUALIFICATION PATH")
                for line in resolved_objective_message(
                    r, tag, promotion, "PRIMARY TARGET"
                ) or []:
                    out(line)

            if (
                len(rivals) >= promotion
                and primary_status == "CONTENDING"
            ):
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

            out()
            out("COMBINED RIVAL RESULTS WATCH")

            if any(t["stale_live"] for t in teams.values()):
                out(
                    "WARNING: Combined scenarios "
                    "withheld pending refresh."
                )
            else:
                for line in combined_rival_watch(
                    r, tag, promotion, "PRIMARY TARGET"
                ):
                    out(line)

                if promotion > 1:
                    out()
                    for line in combined_rival_watch(
                        r, tag, 1, "FIRST PLACE"
                    ):
                        out(line)

                if demotion:
                    out()
                    for line in combined_rival_watch(
                        r, tag, safe_rank, "RELEGATION SAFETY"
                    ):
                        out(line)

            out()
            out("INDIVIDUAL WAR SCORING TARGETS")

            if any(t["stale_live"] for t in teams.values()):
                out(
                    "WARNING: War targets withheld "
                    "pending data refresh."
                )
            else:
                for line in individual_war_targets(
                    r, tag, promotion, "PRIMARY TARGET"
                ):
                    out(line)

                if promotion > 1:
                    out()
                    for line in individual_war_targets(
                        r, tag, 1, "FIRST PLACE"
                    ):
                        out(line)

                if demotion:
                    out()
                    for line in individual_war_targets(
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
