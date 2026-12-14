"""BNSN shared qualification intelligence v0.19K-A."""

import argparse
import json
from datetime import datetime, timezone

import cwl_race_intelligence as race

VERSION = "0.19K-A-season-candidate1"


def objective(result, tag, places):
    if places <= 0:
        return {"status": "NOT_APPLICABLE"}

    teams = result["teams"]
    own = teams[tag]

    if result.get("issues") or any(
        t.get("stale_live") for t in teams.values()
    ):
        return {"status": "UNVERIFIED"}

    best, worst = race.rank_bounds(teams, tag)

    threshold, limiting = race.joint_guarantee(
        teams, tag, places, result["live_bonus"]
    )

    if best > places:
        status = "ELIMINATED"
    elif worst <= places or own["current"] >= threshold:
        status = "CLINCHED"
    else:
        status = "CONTENDING"

    return {
        "status": status,
        "qualifying_places": places,
        "guarantee_threshold": threshold,
        "points_to_guarantee": (
            max(0, threshold - own["current"])
            if status == "CONTENDING" else None
        ),
        "guarantee_within_capacity": (
            own["maximum"] >= threshold
            if status == "CONTENDING" else None
        ),
        "limiting_rivals": [
            {
                "clans": [teams[t]["name"] for t in group],
                "shared_unresolved_bonuses": shared
            }
            for group, shared in limiting
        ] if status == "CONTENDING" else []
    }


def summarize(result, tag):
    teams = result["teams"]
    own = teams[tag]

    name = race.CLANS[tag][0]
    info = race.rule_provider.resolve(result["season"], tag, len(teams))
    league = info["league"] or "UNVERIFIED"
    rules = info["rules"]
    promotion = rules["promotion_slots"] if rules else None
    demotion = rules["relegation_slots"] if rules else None

    issues = list(result.get("issues") or [])

    if any(t.get("stale_live") for t in teams.values()):
        issues.append("Stale live-war observations")

    best, worst = race.rank_bounds(teams, tag)

    rank = 1 + sum(
        t["current"] > own["current"]
        for k, t in teams.items() if k != tag
    )

    first_place = objective(result, tag, 1)

    promotion_status = (
        {"status": "NOT_APPLICABLE"}
        if promotion == 0
        else {"status": "UNVERIFIED"} if promotion is None
        else objective(result, tag, promotion)
    )

    safety = (
        objective(result, tag, len(teams) - demotion)
        if demotion else {"status": "UNVERIFIED" if demotion is None else "NOT_APPLICABLE"}
    )

    projected = own.get("adjusted_projection")
    projected_rank = None

    if projected is not None and all(
        t.get("adjusted_projection") is not None
        for t in teams.values()
    ):
        projected_rank = 1 + sum(
            t["adjusted_projection"] > projected
            for k, t in teams.items() if k != tag
        )

    return {
        "version": VERSION,
        "source_evidence": result.get("source_evidence"),
        "league_rules": info,
        "qualification_rules_valid": rules is not None,
        "clan_tag": tag,
        "clan_name": name,
        "league": league,
        "season": result["season"],
        "group_size": len(teams),
        "total_rounds": result["rounds"],
        "war_size": result["size"],
        "completed_wars": own["played"],
        "remaining_wars": own["remaining"],
        "season_finalized": (
            not issues and all(
                t["remaining"] == 0 for t in teams.values()
            )
        ),
        "data_valid": not issues,
        "issues": issues,
        "current_rank": rank,
        "best_rank_bound": best if not issues else None,
        "worst_rank_bound": worst if not issues else None,
        "secured_finishing_rank": (
            best if best == worst and not issues else None
        ),
        "finalized_points": own["final"],
        "live_battle_stars": own["live"],
        "secured_live_bonus": own["secured_bonus"],
        "effective_points": own["current"],
        "maximum_points": own["maximum"],
        "projected_points": projected,
        "projected_rank": projected_rank,
        "points_behind_leader": (
            max(t["current"] for t in teams.values())
            - own["current"]
        ),
        "first_place": first_place,
        "promotion": promotion_status,
        "relegation_safety": safety,
        "relegation_slots": demotion,
        "remaining_opponents": own["unresolved_opponents"]
    }


def collect(season=None):
    output = []

    for result in race.collect(season):
        for tag in result["tracked"]:
            if tag not in result.get("teams", {}):
                name = race.CLANS[tag][0]
                league = "UNVERIFIED"

                output.append({
                    "version": VERSION,
                    "clan_tag": tag,
                    "clan_name": name,
                    "league": league,
                    "season": result["season"],
                    "source_evidence": result.get(
                        "source_evidence"
                    ),
                    "data_valid": False,
                    "issues": result.get("issues") or [
                        "Qualification team data unavailable"
                    ],
                    "current_rank": None,
                    "effective_points": None,
                    "maximum_points": None,
                    "secured_finishing_rank": None,
                    "season_finalized": False,
                    "first_place": {"status": "UNVERIFIED"},
                    "promotion": {"status": "UNVERIFIED"},
                    "relegation_safety": {
                        "status": "UNVERIFIED"
                    }
                })
                continue
            output.append(summarize(result, tag))

    return {
        "version": VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "clans": output
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--season", default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    data = collect(args.season)

    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        print("===== BNSN QUALIFICATION INTELLIGENCE =====")
        print("Version:", VERSION)

        for clan in data["clans"]:
            print()
            print(clan["clan_name"], "|", clan["league"])
            print("Current rank:", clan["current_rank"])
            print("Effective points:", clan["effective_points"])
            print("Maximum points:", clan["maximum_points"])
            print("First place:", clan["first_place"]["status"])
            print("Promotion:", clan["promotion"]["status"])
            print("Safety:", clan["relegation_safety"]["status"])
            print("Secured rank:", clan["secured_finishing_rank"])
            print("Season finalized:", clan["season_finalized"])
            print("Data valid:", clan["data_valid"])
            for issue in clan["issues"]:
                print("REVIEW:", issue)

        print()
        print("Tracked clans:", len(data["clans"]))
        print("===== QUALIFICATION INTELLIGENCE COMPLETE =====")
