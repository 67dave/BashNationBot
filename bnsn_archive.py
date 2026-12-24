import hashlib
import json
import os
import sqlite3

from pathlib import Path
from datetime import datetime, timezone
from contextlib import closing

ROOT = Path(__file__).resolve().parent
DB = ROOT / "data" / "clan.db"
OUTPUT = ROOT / "data" / "bnsn"

os.umask(0o077)

TABLES = [
    "wars",
    "participation",
    "war_observations",
    "war_score_history",
    "war_attacks",
    "war_roster_history",
    "cwl_seasons",
    "cwl_group_observations",
    "cwl_wars",
    "cwl_war_observations",
    "cwl_attacks",
    "cwl_standings_history",
    "player_snapshots",
    "player_profile_history",
    "player_level_current",
    "player_upgrade_history",
    "clan_roster_history",
    "newsroom_stories",
    "ai_generations"
]


def now():
    return datetime.now(timezone.utc)


def fingerprint(db):

    rows = db.execute("""
        SELECT war_tag, raw_json
        FROM cwl_wars
        WHERE state='warEnded'
        ORDER BY war_tag
    """).fetchall()

    own = db.execute("""
        SELECT war_id, raw_json
        FROM wars
        WHERE state='warEnded'
        ORDER BY war_id
    """).fetchall()

    payload = json.dumps(
        [rows, own],
        sort_keys=True
    )

    return hashlib.sha256(
        payload.encode()
    ).hexdigest()


def preserve():

    OUTPUT.mkdir(
        parents=True, exist_ok=True
    )

    with closing(sqlite3.connect(
        DB.as_uri() + "?mode=ro",
        uri=True, timeout=30
    )) as source:

        digest = fingerprint(source)

        marker = OUTPUT / "latest.json"

        if marker.exists():

            previous = json.loads(
                marker.read_text()
            )

            if previous.get("fingerprint") == digest:

                if (
                    (OUTPUT / previous["database"]).exists()
                    and
                    (OUTPUT / previous["package"]).exists()
                ):
                    print("No newly finalized results.")
                    return

        stamp = now().strftime(
            "%Y-%m-%d_%H%M%S_%f"
        )

        backup = OUTPUT / f"bnsn-{stamp}.db"
        package = OUTPUT / f"bnsn-{stamp}.json"

        with closing(sqlite3.connect(backup)) as target:

            source.backup(target)

            integrity = target.execute(
                "PRAGMA quick_check"
            ).fetchone()[0]

            if integrity != "ok":
                raise RuntimeError(
                    "Database integrity check failed."
                )

            digest = fingerprint(target)

            target.row_factory = sqlite3.Row

            tables = {
                row[0] for row in target.execute("""
                    SELECT name FROM sqlite_master
                    WHERE type='table'
                """)
            }

            export = {
                "format_version": 1,
                "created_at": now().isoformat(),
                "database_integrity": integrity,
                "fingerprint": digest,
                "missing_tables": [],
                "tables": {}
            }

            for table in TABLES:

                if table not in tables:
                    export["missing_tables"].append(table)
                    continue

                rows = [
                    dict(row)
                    for row in target.execute(
                        f"SELECT * FROM {table}"
                    )
                ]

                export["tables"][table] = rows

                print(f"{table}: {len(rows)} records")

            completed = [
                dict(row)
                for row in target.execute("""
                    SELECT season_id,
                           round_number,
                           COUNT(*) AS matchups,
                           SUM(
                               CASE
                                   WHEN state='warEnded'
                                   THEN 1 ELSE 0
                               END
                           ) AS completed
                    FROM cwl_wars
                    GROUP BY season_id, round_number
                    ORDER BY season_id, round_number
                """)
            ]

            export["round_status"] = completed

        temporary = package.with_suffix(".tmp")

        temporary.write_text(
            json.dumps(
                export,
                ensure_ascii=False,
                indent=2
            ),
            encoding="utf-8"
        )

        temporary.replace(package)

        latest = {
            "created_at": now().isoformat(),
            "fingerprint": digest,
            "database": backup.name,
            "package": package.name,
            "round_status": completed
        }

        temporary_marker = OUTPUT / "latest.tmp"

        temporary_marker.write_text(
            json.dumps(latest, indent=2)
        )

        temporary_marker.replace(marker)

        print("\nROUND COMPLETION STATUS")

        for row in completed:

            print(
                "Round", row["round_number"],
                "| Completed:", row["completed"],
                "/", row["matchups"],
                "| Matchups archived"
            )

        print("\nBNSN ARCHIVE CREATED")
        print("Database:", backup.name)
        print("Package:", package.name)
        print("Database integrity:", integrity)


if __name__ == "__main__":
    preserve()

    # Old copies are removed only when the newest one holds all their history.
    try:
        import bnsn_archive_prune
        bnsn_archive_prune.prune(OUTPUT)
    except Exception as error:
        print("Old copies not checked:", error)
