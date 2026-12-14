"""Shared qualification intelligence in comparison mode."""

import json
import argparse
from pathlib import Path

import cwl_qualification as legacy
import cwl_round_scenarios as advanced

VERSION = "0.19N-C5-season-candidate1"


def observations(rows):

    result = {
        r["war_tag"]: (
            r["round"],
            r["state"],
            r["observed_at"],
            r["end_time"]
        )
        for r in rows
    }

    if len(result) != len(rows):
        raise ValueError("Duplicate war observations")

    return result


def reconcile(old, new):

    try:

        a = new["source_evidence"]
        b = old["source_evidence"]

        checks = {
            "legacy_valid": old["data_valid"],
            "league_rules": (old.get("qualification_rules_valid") is True
                             and old["league_rules"] == new["league_rules"]),
            "clan": old["clan_tag"] == new["clan_tag"],
            "season": old["season"] == new["season"],
            "group": new["group_id"] == b["group_id"],
            "database": (
                Path(new["database"]).resolve()
                == Path(b["database"]).resolve()
            ),
            "group_observation": (
                a["group_observed_at"]
                == b["group_observed_at"]
            ),
            "war_observations": (
                observations(a["wars"])
                == observations(b["war_observations"])
            ),
            "finalization": (
                old["season_finalized"]
                == new["season_finalized"]
            ),
            "scoring_capacity": (
                old["maximum_points"]
                == new["analysis"]["ceiling"]
            ),
            "archive_count": (
                len(a["wars"])
                == b["archived_wars"]
                == b["expected_released_wars"]
            )
        }

    except (KeyError, TypeError, ValueError) as exc:

        return {
            "matched": False,
            "reason": str(exc),
            "checks": {}
        }

    return {
        "matched": all(checks.values()),
        "checks": checks
    }


def collect(season=None):

    data = legacy.collect(season)

    structured = {}

    advanced_error = None

    try:

        advanced.collect(
            season=season,
            structured=structured
        )

    except Exception as exc:

        structured.clear()
        advanced_error = str(exc)

    for clan in data["clans"]:

        tag = clan["clan_tag"]

        new = structured.get(tag)

        clan["qualification_method"] = "LEGACY"

        clan["final_round_intelligence"] = None

        clan["qualification_comparison"] = {
            "status": "UNAVAILABLE",
            "reason": advanced_error
        }

        if new is None:
            continue

        reconciliation = reconcile(clan, new)

        if not reconciliation["matched"]:

            clan["qualification_comparison"] = {
                "status": "SNAPSHOT_MISMATCH",
                "reconciliation": reconciliation
            }

            continue

        differences = []

        for key, obj in new["objectives"].items():

            before = clan[key]["status"]
            after = obj["status"]

            if before != after:

                differences.append({
                    "objective": key,
                    "legacy": before,
                    "advanced": after
                })

        clan["qualification_comparison"] = {
            "status": (
                "REVIEW" if differences else "AGREEMENT"
            ),
            "reconciliation": reconciliation,
            "objective_differences": differences,
            "legacy_rank_bounds": [
                clan["best_rank_bound"],
                clan["worst_rank_bound"]
            ],
            "advanced_rank_bounds": [
                new["best_rank_bound"],
                new["worst_rank_bound"]
            ]
        }

        clan["final_round_intelligence"] = new

    data["unified_provider_version"] = VERSION

    data["authority_mode"] = "LEGACY_WITH_COMPARISON"
    data["publication_allowed"] = False
    data["integration_candidate"] = True

    return data


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument("--season")

    args = parser.parse_args()

    print(json.dumps(
        collect(args.season),
        indent=2,
        ensure_ascii=False,
        allow_nan=False
    ))
