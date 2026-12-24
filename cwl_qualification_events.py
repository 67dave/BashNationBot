"""BNSN private qualification event ledger v0.19N-C6."""

import argparse
import json
import sqlite3
import os

from pathlib import Path
from datetime import datetime, timezone
from contextlib import closing

import cwl_qualification_unified as qualification

ROOT = Path(__file__).resolve().parent
DB = ROOT / "data/qualification_events.db"
VERSION = "0.19N-C7-season-guard2"
MAX_AGE = 900

EXPECTED = {
    "#YOURCLANTAG",
    "#FAMILYCLAN_2",
    "#FAMILYCLAN_3",
    "#FAMILYCLAN_4",
    "#FAMILYCLAN_5"
}

OBJECTIVES = {
    "first_place": {
        "CLINCHED": "FIRST_PLACE_CLINCHED",
        "ELIMINATED": "FIRST_PLACE_ELIMINATED"
    },
    "promotion": {
        "CLINCHED": "PROMOTION_CLINCHED",
        "ELIMINATED": "PROMOTION_ELIMINATED"
    },
    "relegation_safety": {
        "CLINCHED": "SAFETY_CLINCHED",
        "ELIMINATED": "RELEGATION_UNAVOIDABLE"
    }
}

TERMINAL = {"CLINCHED", "ELIMINATED"}


def utcnow():
    return datetime.now(timezone.utc)


def encode(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True
    )


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS qualification_state (
            season TEXT NOT NULL,
            clan_tag TEXT NOT NULL,
            group_id TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            snapshot_json TEXT NOT NULL,
            health TEXT NOT NULL,
            quarantined INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (season, clan_tag)
        );

        CREATE TABLE IF NOT EXISTS qualification_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            detected_at TEXT NOT NULL,
            season TEXT NOT NULL,
            clan_tag TEXT NOT NULL,
            clan_name TEXT NOT NULL,
            group_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            previous_json TEXT,
            current_json TEXT,
            evidence_json TEXT NOT NULL,
            publication_status TEXT NOT NULL
                DEFAULT 'PRIVATE'
        );
    """)


def timestamp(value):
    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )


def fresh(value, now):
    age = (now - timestamp(value)).total_seconds()
    return 0 <= age <= MAX_AGE


def validate(clan, now):
    if not clan.get("data_valid"):
        return "Qualification data invalid"

    e = clan.get("source_evidence") or {}

    try:
        if not e["group_id"]:
            return "Missing group identity"

        wars = e["war_observations"]

        if not (
            len(wars)
            == e["expected_released_wars"]
            == e["archived_wars"]
        ):
            return "Incomplete archive"

        if len({w["war_tag"] for w in wars}) != len(wars):
            return "Duplicate war records"

        for w in wars:
            timestamp(w["observed_at"])

            if w["state"] not in (
                "preparation", "inWar", "warEnded"
            ):
                return "Unknown war state"

        unfinished = [
            w for w in wars
            if w["state"] != "warEnded"
        ]

        if clan["season_finalized"]:
            expected = (
                clan["group_size"]
                * clan["total_rounds"] // 2
            )

            if unfinished or len(wars) != expected:
                return "Finalization not verified"

        else:
            if not fresh(e["group_observed_at"], now):
                return "Stale league group observation"

            for w in unfinished:
                if not fresh(w["observed_at"], now):
                    return "Stale unfinished war observation"

                if w["state"] == "preparation":
                    start = datetime.strptime(
                        w["start_time"],
                        "%Y%m%dT%H%M%S.%fZ"
                    ).replace(tzinfo=timezone.utc)

                    if start <= now:
                        return "Preparation state awaiting refresh"

        if any(
            clan[k]["status"] not in (
                "CONTENDING", "CLINCHED",
                "ELIMINATED", "NOT_APPLICABLE"
            )
            for k in OBJECTIVES
        ):
            return "Unverified objective"

    except (KeyError, TypeError, ValueError) as exc:
        return f"Invalid source evidence: {exc}"

    return None


def record(db, clan, kind, previous, current, now):
    db.execute("""
        INSERT INTO qualification_events (
            detected_at, season, clan_tag, clan_name,
            group_id, event_type, previous_json,
            current_json, evidence_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        now.isoformat(),
        clan["season"],
        clan["clan_tag"],
        clan["clan_name"],
        clan["source_evidence"]["group_id"],
        kind,
        encode(previous),
        encode(current),
        encode(clan)
    ))

    print(
        "PRIVATE EVENT:",
        clan["clan_name"], "|", kind
    )


def newly_proven(old, new):
    """A clan whose league was missing may gain a proven one; nothing else may change."""
    return bool(
        old and new
        and old.get("status") == "UNVERIFIED" and old.get("league") is None
        and new.get("status") == "VERIFIED"
        and all(old.get(k) == new.get(k)
                for k in ("version", "season", "clan_tag", "group_size"))
    )


def verify_migration(db, data):
    """Private detection only for the explicitly migrated December baseline.

    Never silently rebaseline an old ledger, or authorize public publication.
    Must run inside the same write transaction as the event update.
    """
    if data.get("publication_allowed") is not False:
        raise ValueError("Private-only qualification payload required")
    if data.get("integration_candidate") is not True:
        raise ValueError("Expected season-aware qualification payload")
    for clan in data["clans"]:
        season, tag = clan["season"], clan["clan_tag"]
        if season != "2026-12":
            # Later seasons start clean. cwl_league_rules decides which seasons
            # have reviewed rules; without them validate() withholds the clan.
            continue
        row = db.execute("""
            SELECT replacement_snapshot FROM qualification_rules_migrations
            WHERE season=? AND clan_tag=? AND migration_version=?
        """, (season, tag, "CWL-RULES-1.0")).fetchone()
        state = db.execute("""
            SELECT snapshot_json, group_id FROM qualification_state
            WHERE season=? AND clan_tag=?
        """, (season, tag)).fetchone()
        if row is None or state is None:
            raise ValueError("Audited migration missing: " + tag)
        migrated = json.loads(row[0])
        previous = json.loads(state[0])
        rules = clan.get("league_rules")
        if not rules or any(
            rules != old and not newly_proven(old, rules)
            for old in (migrated.get("league_rules"), previous.get("league_rules"))
        ):
            raise ValueError("Rules evidence changed; explicit review required: " + tag)
        if (clan.get("source_evidence") or {}).get("group_id") != state[1]:
            raise ValueError("Group identity changed; explicit review required: " + tag)


def season_issue(db, clan):
    """Seasons after December: rules must not change once a baseline exists."""
    if clan["season"] == "2026-12" or not clan.get("league_rules"):
        return None
    row = db.execute("""
        SELECT snapshot_json FROM qualification_state
        WHERE season=? AND clan_tag=?
    """, (clan["season"], clan["clan_tag"])).fetchone()
    if row and json.loads(row[0]).get("league_rules") != clan["league_rules"]:
        return "League rules changed since the season baseline"
    return None


def update(db, data, now=None):
    now = now or utcnow()
    clans = data["clans"]

    tags = [c["clan_tag"] for c in clans]

    if len(tags) != len(set(tags)) or not set(tags) <= EXPECTED:
        raise ValueError(
            "Unexpected or duplicate tracked clan snapshot"
        )

    # A clan can sit out a season or be drawn later than the others.
    # December keeps its original all-clans check.
    if set(tags) != EXPECTED:
        if any(c["season"] == "2026-12" for c in clans):
            raise ValueError("Incomplete tracked clan snapshot")
        print("Clans without a CWL group:", len(EXPECTED - set(tags)))

    db.execute("BEGIN IMMEDIATE")

    try:
        verify_migration(db, data)
        for clan in clans:
            season = clan["season"]
            tag = clan["clan_tag"]
            e = clan.get("source_evidence") or {}
            gid = e.get("group_id")
            issue = validate(clan, now) or season_issue(db, clan)

            row = db.execute("""
                SELECT group_id, snapshot_json,
                       health, quarantined
                FROM qualification_state
                WHERE season=? AND clan_tag=?
            """, (season, tag)).fetchone()

            if row is None:
                if issue:
                    print("BASELINE WITHHELD:", tag, issue)
                    continue

                db.execute("""
                    INSERT INTO qualification_state
                    VALUES (?, ?, ?, ?, ?, 'VALID', 0)
                """, (
                    season, tag, gid,
                    now.isoformat(), encode(clan)
                ))

                print("BASELINE:", clan["clan_name"])
                continue

            old_gid, raw, health, quarantined = row
            old = json.loads(raw)

            if not gid:
                gid = old_gid
                clan = dict(clan)
                clan["source_evidence"] = {"group_id": gid}

            if quarantined:
                print("REVIEW REQUIRED:", clan["clan_name"])
                continue

            if gid != old_gid:
                record(
                    db, clan, "CORRECTION_REQUIRED",
                    old_gid, gid, now
                )

                db.execute("""
                    UPDATE qualification_state
                    SET quarantined=1
                    WHERE season=? AND clan_tag=?
                """, (season, tag))

                continue

            if issue:
                if health != "UNVERIFIED":
                    record(
                        db, clan, "DATA_UNVERIFIED",
                        health, issue, now
                    )

                    db.execute("""
                        UPDATE qualification_state
                        SET health='UNVERIFIED'
                        WHERE season=? AND clan_tag=?
                    """, (season, tag))

                continue

            corrections = []

            for key in OBJECTIVES:
                before = old[key]["status"]
                after = clan[key]["status"]

                if before in TERMINAL and before != after:
                    corrections.append({
                        "objective": key,
                        "previous": before,
                        "current": after
                    })

            old_rank = old["secured_finishing_rank"]
            new_rank = clan["secured_finishing_rank"]

            if old_rank is not None and old_rank != new_rank:
                corrections.append({
                    "field": "secured_finishing_rank",
                    "previous": old_rank,
                    "current": new_rank
                })

            if (
                old["season_finalized"]
                and not clan["season_finalized"]
            ):
                corrections.append({
                    "field": "season_finalized",
                    "previous": True,
                    "current": False
                })

            if corrections:
                record(
                    db, clan, "CORRECTION_REQUIRED",
                    None, corrections, now
                )

                db.execute("""
                    UPDATE qualification_state
                    SET quarantined=1
                    WHERE season=? AND clan_tag=?
                """, (season, tag))

                continue

            if health == "UNVERIFIED":
                record(
                    db, clan, "DATA_RESTORED",
                    "UNVERIFIED", "VALID", now
                )

            for key, mapping in OBJECTIVES.items():
                before = old[key]["status"]
                after = clan[key]["status"]

                if before == "CONTENDING" and after in mapping:
                    record(
                        db, clan, mapping[after],
                        before, after, now
                    )

            if old_rank is None and new_rank is not None:
                record(
                    db, clan, "RANK_SECURED",
                    old_rank, new_rank, now
                )

            if (
                not old["season_finalized"]
                and clan["season_finalized"]
            ):
                record(
                    db, clan, "SEASON_FINALIZED",
                    False, True, now
                )

            db.execute("""
                UPDATE qualification_state
                SET updated_at=?, snapshot_json=?,
                    health='VALID'
                WHERE season=? AND clan_tag=?
            """, (
                now.isoformat(), encode(clan),
                season, tag
            ))

        db.commit()

    except Exception:
        db.rollback()
        raise


def report(db):
    print("===== BNSN QUALIFICATION EVENT LEDGER =====")
    print("Version:", VERSION)

    print("\nTRACKED STATES")

    for row in db.execute("""
        SELECT season, clan_tag, health,
               quarantined, updated_at
        FROM qualification_state
        ORDER BY season, clan_tag
    """):
        print(*row, sep=" | ")

    print("\nPRIVATE EVENTS")

    for row in db.execute("""
        SELECT id, detected_at, clan_name,
               event_type, current_json
        FROM qualification_events
        ORDER BY id DESC LIMIT 50
    """):
        print(*row, sep=" | ")

    print("\n===== QUALIFICATION EVENT LEDGER COMPLETE =====")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()

    os.umask(0o077)

    if args.report:
        with closing(sqlite3.connect(
            DB.as_uri() + "?mode=ro", uri=True
        )) as db:
            report(db)
        return

    with closing(sqlite3.connect(
        DB, timeout=30
    )) as db:
        initialize(db)
        update(db, qualification.collect())

        print("Tracked states:", db.execute(
            "SELECT COUNT(*) FROM qualification_state"
        ).fetchone()[0])

        print("Recorded events:", db.execute(
            "SELECT COUNT(*) FROM qualification_events"
        ).fetchone()[0])


if __name__ == "__main__":
    main()
