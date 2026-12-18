"""BNSN shared backend intelligence interface v0.19K-E1."""

import argparse
import json
import sqlite3

from pathlib import Path
from contextlib import closing
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import cwl_race_intelligence as race
import cwl_qualification_paths as paths
import cwl_finalized_standings as finalized
import cwl_qualification_events as events
from cwl_season_outcome import extend_payload

ROOT = Path(__file__).resolve().parent
VERSION = "0.19K-E2"
SCHEMA_VERSION = 1


def utcnow():
    return datetime.now(timezone.utc)


def event_history(season):
    path = ROOT / "data/qualification_events.db"

    if not path.exists():
        return {
            "available": False,
            "events": [],
            "states": []
        }

    with closing(sqlite3.connect(
        path.as_uri() + "?mode=ro",
        uri=True,
        timeout=15
    )) as db:

        db.row_factory = sqlite3.Row
        db.execute("BEGIN")

        states = [
            dict(row) for row in db.execute("""
                SELECT clan_tag, group_id,
                       updated_at, health, quarantined
                FROM qualification_state
                WHERE season=?
                ORDER BY clan_tag
            """, (season,))
        ]

        history = []

        for row in db.execute("""
            SELECT id, detected_at, clan_tag,
                   clan_name, group_id, event_type,
                   previous_json, current_json,
                   publication_status
            FROM qualification_events
            WHERE season=?
            ORDER BY id DESC LIMIT 100
        """, (season,)):

            item = dict(row)

            item["previous"] = json.loads(
                item.pop("previous_json") or "null"
            )

            item["current"] = json.loads(
                item.pop("current_json") or "null"
            )

            history.append(item)

    return {
        "available": True,
        "scope": "Latest 100 private events for season",
        "events": history,
        "states": states
    }


def collect(season=None):
    season = season or datetime.now(
        ZoneInfo("America/New_York")
    ).strftime("%Y-%m")

    groups = race.collect(season)
    historical = finalized.collect(season)

    clans = {}
    issues = []

    for group in groups:
        for tag in group["tracked"]:

            if tag in clans:
                issues.append(
                    f"Duplicate clan group: {tag}"
                )
                clans[tag] = {
                    "clan_tag": tag,
                    "data_valid": False,
                    "issues": ["Duplicate clan group"]
                }
                continue

            if tag not in group.get("teams", {}):
                clans[tag] = {
                    "clan_tag": tag,
                    "data_valid": False,
                    "issues": group.get("issues") or [
                        "Missing team data"
                    ],
                    "source_evidence": group.get(
                        "source_evidence"
                    )
                }
                continue

            summary = paths.summarize(group, tag)

            problem = events.validate(
                summary, utcnow()
            )

            summary["scoring_valid"] = bool(
                summary.get("data_valid")
            )
            summary["qualification_event_eligible"] = (
                problem is None
            )
            summary["qualification_event_issue"] = problem

            rules_only_unverified = (
                problem == "Unverified objective"
                and summary["scoring_valid"]
                and summary.get("qualification_rules_valid")
                    is False
                and summary.get("first_place", {}).get("status")
                    in ("CLINCHED", "ELIMINATED", "CONTENDING")
                and summary.get("promotion", {}).get("status")
                    == "UNVERIFIED"
                and summary.get(
                    "relegation_safety", {}
                ).get("status") == "UNVERIFIED"
            )

            if rules_only_unverified:
                summary.setdefault(
                    "qualification_issues", []
                ).append(problem)

            if problem and not rules_only_unverified:
                summary["scoring_valid"] = False
                summary["data_valid"] = False

                summary.setdefault(
                    "issues", []
                ).append(problem)

                for key in (
                    "first_place",
                    "promotion",
                    "relegation_safety"
                ):
                    summary[key] = {
                        "status": "UNVERIFIED"
                    }

                summary["qualification_paths"] = None
                summary["secured_finishing_rank"] = None
                summary["season_finalized"] = None

            summary["stars"] = {
                "finalized": summary["finalized_points"],
                "live_battle": summary["live_battle_stars"],
                "current": (
                    summary["finalized_points"]
                    + summary["live_battle_stars"]
                ),
                "secured_live_bonus": (
                    summary["secured_live_bonus"]
                ),
                "effective": summary["effective_points"],
                "maximum": summary["maximum_points"],
                "projected": summary["projected_points"]
            }

            e = summary.get("source_evidence") or {}

            matching = [
                h for h in historical
                if h["group_id"] == e.get("group_id")
                and h["source_database"] == e.get("database")
            ]

            summary["finalized_round_standings"] = (
                matching[0]
                if len(matching) == 1
                and matching[0]["valid"]
                else None
            )

            clans[tag] = summary

    for tag, info in race.CLANS.items():

        if tag not in clans:
            clans[tag] = {
                "clan_tag": tag,
                "clan_name": info[0],
                "data_valid": False,
                "issues": ["League group unavailable"]
            }

    ledger = event_history(season)

    return extend_payload({
        "schema_version": SCHEMA_VERSION,
        "interface_version": VERSION,
        "visibility": "PRIVATE_BACKEND",
        "season": season,
        "generated_at": utcnow().isoformat(),
        "data_valid": (
            not issues and all(
                c["data_valid"] for c in clans.values()
            )
        ),
        "scoring_valid": (not issues and all(
            c.get("scoring_valid") is True for c in clans.values()
        )),
        "qualification_rules_valid": (not issues and all(
            c.get("qualification_rules_valid") is True for c in clans.values()
        )),
        "qualification_event_eligible": (not issues and all(
            c.get("qualification_event_eligible") is True for c in clans.values()
        )),
        "issues": issues,
        "scoring_definitions": {
            "finalized": "Stars from all finalized wars",
            "live_battle": "Battle stars in unfinished wars",
            "current": "Finalized plus live battle stars",
            "secured_live_bonus": "Unfinalized secured bonus stars",
            "effective": "Current plus secured live bonus stars",
            "maximum": "Mathematical scoring ceiling",
            "projected": "Estimate, not a guaranteed result",
            "finalized_round_standings": (
                "Historical standings through a fully completed "
                "round, excluding all later rounds"
            )
        },
        "clans": clans,
        "qualification_ledger": ledger
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument("--season")
    parser.add_argument("--clan")

    args = parser.parse_args()

    payload = collect(args.season)

    if args.clan:
        tag = "#" + args.clan.lstrip("#").upper()

        if tag not in payload["clans"]:
            parser.error("Unknown tracked clan")

        payload["clans"] = {
            tag: payload["clans"][tag]
        }

        ledger = payload["qualification_ledger"]

        for key in ("events", "states"):
            ledger[key] = [
                item for item in ledger[key]
                if item["clan_tag"] == tag
            ]

    print(json.dumps(
        payload,
        indent=2,
        ensure_ascii=False,
        allow_nan=False
    ))
