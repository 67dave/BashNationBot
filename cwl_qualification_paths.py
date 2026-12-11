"""BNSN structured qualification paths v0.19K-C."""

from itertools import combinations

import cwl_race_intelligence as race
import cwl_qualification as qualification

VERSION = "0.19K-C"


def war_targets(r, tag, places):
    status = qualification.objective(r, tag, places)

    if status["status"] != "CONTENDING":
        return {
            "status": status["status"],
            "wars": []
        }

    teams = r["teams"]
    own = teams[tag]
    adjusted = {t: dict(v) for t, v in teams.items()}
    bonuses = dict(r["live_bonus"])
    wars = []

    for rival in teams:
        if rival == tag:
            continue

        if rival in own["completed_opponents"]:
            continue

        w = dict(own.get("war_capacity", {}).get(
            rival, {
                "round": None,
                "state": "unreleased",
                "minimum": 0,
                "maximum": 3 * r["size"],
                "bonus": 10
            }
        ))

        w["opponent_tag"] = rival
        w["opponent"] = teams[rival]["name"]
        wars.append(w)

        if w["bonus"]:
            adjusted[rival]["maximum"] -= bonuses.get(
                (rival, tag), 10
            )
            bonuses[(rival, tag)] = 0

    wars.sort(key=lambda w: (
        w["round"] is None,
        w["round"] or 0,
        w["opponent"]
    ))

    threshold, _ = race.joint_guarantee(
        adjusted, tag, places, bonuses
    )

    assumed_bonus = sum(w["bonus"] for w in wars)

    capacity = (
        own["final"] + assumed_bonus
        + sum(w["maximum"] for w in wars)
    )

    if capacity != own["maximum"]:
        return {
            "status": "UNVERIFIED",
            "reason": "War capacity does not reconcile",
            "wars": []
        }

    required = max(
        0, threshold - own["final"] - assumed_bonus
    )

    allocations = race.allocate_war_targets(
        wars, required
    )

    for i, w in enumerate(wars):
        allocation = (
            allocations[i] if allocations is not None
            else None
        )

        w["target"] = allocation

        if allocation is not None:
            w["additional_balanced_stars"] = max(
                0, allocation["balanced_target"]
                - w["minimum"]
            )

            w["additional_minimum_stars"] = max(
                0, allocation["minimum_required"]
                - w["minimum"]
            )

    return {
        "status": "CONTENDING",
        "assumption": (
            "Win every unfinished war where victory "
            "is not excluded by star bounds"
        ),
        "conditional_guarantee": threshold,
        "finalized_points": own["final"],
        "assumed_remaining_bonuses": assumed_bonus,
        "maximum_points": capacity,
        "guarantee_within_capacity": threshold <= capacity,
        "guarantee_gap": max(0, threshold - capacity),
        "required_unfinished_war_stars": required,
        "additional_battle_stars_required": max(
            0, required - sum(w["minimum"] for w in wars)
        ),
        "wars": wars,
        "joint_attainability_proven": False
    }


def rival_outcomes(r, tag, places):
    status = qualification.objective(r, tag, places)

    if status["status"] != "CONTENDING":
        return {
            "status": status["status"],
            "outcomes": []
        }

    teams = r["teams"]
    own = teams[tag]
    adjusted = {t: dict(v) for t, v in teams.items()}
    bonuses = dict(r["live_bonus"])
    rivals = [t for t in teams if t != tag]

    for rival in rivals:
        if rival in own["completed_opponents"]:
            continue

        if bonuses.get((tag, rival), 10) == 0:
            return {
                "status": "ASSUMPTION_EXCLUDED",
                "reason": (
                    "Winning every unfinished war "
                    "is excluded by current star bounds"
                ),
                "outcomes": []
            }

        adjusted[rival]["maximum"] -= bonuses.get(
            (rival, tag), 10
        )
        bonuses[(rival, tag)] = 0

    baseline, _ = race.joint_guarantee(
        adjusted, tag, places, bonuses
    )

    outcomes = []

    for a, b in combinations(rivals, 2):
        if b in teams[a]["completed_opponents"]:
            continue

        ab = bonuses.get((a, b), 10)
        ba = bonuses.get((b, a), 10)

        for outcome in ("A", "B", "DRAW"):
            if outcome == "A" and not ab:
                continue
            if outcome == "B" and not ba:
                continue
            if outcome == "DRAW" and not (ab and ba):
                continue

            test = {
                t: dict(v) for t, v in adjusted.items()
            }
            test_bonus = dict(bonuses)

            if outcome != "A":
                test[a]["maximum"] -= ab
                test_bonus[(a, b)] = 0

            if outcome != "B":
                test[b]["maximum"] -= ba
                test_bonus[(b, a)] = 0

            threshold, _ = race.joint_guarantee(
                test, tag, places, test_bonus
            )

            gain = baseline - threshold

            if gain <= 0:
                continue

            winner = (
                a if outcome == "A"
                else b if outcome == "B"
                else None
            )

            outcomes.append({
                "clan_a": teams[a]["name"],
                "clan_a_tag": a,
                "clan_b": teams[b]["name"],
                "clan_b_tag": b,
                "result": "WIN" if winner else "DRAW",
                "winner_tag": winner,
                "winner": (
                    teams[winner]["name"] if winner
                    else None
                ),
                "revised_guarantee": threshold,
                "improvement": gain,
                "guarantee_within_capacity": (
                    threshold <= own["maximum"]
                ),
                "remaining_guarantee_gap": max(
                    0, threshold - own["maximum"]
                )
            })

    outcomes.sort(key=lambda x: (
        -x["improvement"],
        x["revised_guarantee"],
        x["clan_a"],
        x["clan_b"]
    ))

    return {
        "status": "CONTENDING",
        "assumption": "Win every unfinished war",
        "baseline_guarantee": baseline,
        "maximum_points": own["maximum"],
        "baseline_gap": max(
            0, baseline - own["maximum"]
        ),
        "bonus_only": True,
        "joint_attainability_proven": False,
        "outcomes": outcomes[:8]
    }


def summarize(r, tag):
    summary = qualification.summarize(r, tag)

    paths = {}

    for key in (
        "first_place",
        "promotion",
        "relegation_safety"
    ):
        obj = summary[key]

        if obj["status"] != "CONTENDING":
            paths[key] = {
                "status": obj["status"],
                "war_targets": None,
                "rival_outcomes": None
            }
            continue

        places = obj["qualifying_places"]

        paths[key] = {
            "status": obj["status"],
            "war_targets": war_targets(r, tag, places),
            "rival_outcomes": rival_outcomes(
                r, tag, places
            )
        }

    summary["scenario_version"] = VERSION
    summary["qualification_paths"] = paths

    return summary


def collect(season=None):
    from datetime import datetime, timezone

    clans = []

    for r in race.collect(season):
        for tag in r["tracked"]:
            if tag in r.get("teams", {}):
                clans.append(summarize(r, tag))

    return {
        "version": VERSION,
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "clans": clans
    }


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser()
    parser.add_argument("--season", default=None)
    args = parser.parse_args()

    print(json.dumps(
        collect(args.season),
        indent=2,
        ensure_ascii=False
    ))
