import argparse
import contextlib
import io
import json
import sqlite3

from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

import record_book
import story_radar as radar

DB = Path(__file__).resolve().parent / \
    "data/records/record_history.db"


def now():
    return datetime.now(timezone.utc).isoformat()


def encode_score(score):
    values = score if isinstance(score, tuple) else (score,)

    return json.dumps([
        str(Fraction(str(value))) for value in values
    ])


def decode_score(value):
    return tuple(
        Fraction(x) for x in json.loads(value)
    )


def stable_evidence(items):
    return sorted({
        item.rsplit(" | Observed ", 1)[0]
        for item in items
    })


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS current_records (
            scope TEXT NOT NULL,
            category TEXT NOT NULL,
            score TEXT NOT NULL,
            evidence TEXT NOT NULL,
            established_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(scope, category)
        );

        CREATE TABLE IF NOT EXISTS record_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            detected_at TEXT NOT NULL,
            event_type TEXT NOT NULL,
            scope TEXT NOT NULL,
            category TEXT NOT NULL,
            previous_score TEXT,
            new_score TEXT NOT NULL,
            previous_evidence TEXT,
            new_evidence TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS collection_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            observed_at TEXT NOT NULL,
            records_count INTEGER NOT NULL,
            baseline INTEGER NOT NULL,
            changes_count INTEGER NOT NULL
        );
    """)


def collect():
    book = record_book.RecordBook()

    output = io.StringIO()

    with contextlib.redirect_stdout(output):
        for tag, name, path in radar.CLANS:
            record_book.collect_clan(
                book, tag, name, path
            )

    diagnostics = output.getvalue()
    print(diagnostics)

    if "WARNING:" in diagnostics:
        raise SystemExit(
            "STOP: Record collection has warnings. "
            "Existing record history preserved."
        )

    if not book.records:
        raise SystemExit(
            "STOP: No verified finalized records found."
        )

    return book


def update():
    book = collect()
    timestamp = now()

    db = sqlite3.connect(DB, timeout=30)
    db.row_factory = sqlite3.Row

    initialize(db)
    db.commit()

    counts = {}

    try:
        db.execute("BEGIN IMMEDIATE")

        baseline = db.execute("""
            SELECT COUNT(*) FROM collection_runs
        """).fetchone()[0] == 0

        existing = {
            (r["scope"], r["category"]): r
            for r in db.execute(
                "SELECT * FROM current_records"
            )
        }

        missing = set(existing) - set(book.records)

        if missing:
            raise RuntimeError(
                "Previously established categories are "
                "missing from this scan. Review source "
                "coverage before updating."
            )

        for (scope, category), record in sorted(
            book.records.items()
        ):
            score, holders = record

            score_text = encode_score(score)
            holders = stable_evidence(holders)
            evidence = json.dumps(
                holders, ensure_ascii=False
            )

            old = existing.get((scope, category))

            if old is None:
                event = (
                    "INITIAL BASELINE"
                    if baseline
                    else "NEW BENCHMARK"
                )

                established = timestamp

            else:
                previous = decode_score(old["score"])
                current = decode_score(score_text)

                old_holders = set(
                    stable_evidence(json.loads(old["evidence"]))
                )

                new_holders = set(holders)

                established = old["established_at"]

                if current > previous:
                    event = (
                        "PERSONAL BEST"
                        if "| PERSONAL |" in scope
                        else "RECORD BROKEN"
                    )

                    established = timestamp

                elif current < previous:
                    event = "REVIEW REQUIRED: LOWER SCORE"

                elif new_holders - old_holders:
                    event = "TIE OR EVIDENCE UPDATE"

                elif old_holders != new_holders:
                    event = "REVIEW REQUIRED: EVIDENCE CHANGED"

                else:
                    continue

            if event.startswith("REVIEW REQUIRED"):
                print(event, "|", scope, "|", category)
                raise RuntimeError(
                    "Potential source correction detected. "
                    "Transaction cancelled for review."
                )

            db.execute("""
                INSERT INTO record_events (
                    detected_at, event_type,
                    scope, category,
                    previous_score, new_score,
                    previous_evidence, new_evidence
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                timestamp, event, scope, category,
                old["score"] if old else None,
                score_text,
                old["evidence"] if old else None,
                evidence
            ))

            db.execute("""
                INSERT INTO current_records (
                    scope, category, score, evidence,
                    established_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(scope, category)
                DO UPDATE SET
                    score=excluded.score,
                    evidence=excluded.evidence,
                    established_at=excluded.established_at,
                    updated_at=excluded.updated_at
            """, (
                scope, category, score_text, evidence,
                established, timestamp
            ))

            counts[event] = counts.get(event, 0) + 1

        db.execute("""
            INSERT INTO collection_runs (
                observed_at, records_count,
                baseline, changes_count
            )
            VALUES (?, ?, ?, ?)
        """, (
            timestamp, len(book.records),
            int(baseline), sum(counts.values())
        ))

        db.commit()

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()

    print("===== RECORD HISTORY UPDATE =====")
    print("Established categories:", len(book.records))

    if not counts:
        print("No record changes detected.")

    for event, count in sorted(counts.items()):
        print(event + ":", count)

    print("PASS: Record history saved.")


def report():
    print("===== BNSN RECORD HISTORY =====")
    print("Generated UTC:", now())
    print("Initial benchmarks are not broken records.")
    print("Detection time is not exact achievement time.")
    print("Historical backfill may change benchmarks.")

    if not DB.exists():
        print("Record history has not been initialized.")
        return

    db = sqlite3.connect(
        DB.as_uri() + "?mode=ro",
        uri=True, timeout=30
    )
    db.row_factory = sqlite3.Row

    total = db.execute("""
        SELECT COUNT(*) FROM current_records
    """).fetchone()[0]

    print("Established categories:", total)

    last = db.execute("""
        SELECT * FROM collection_runs
        ORDER BY id DESC LIMIT 1
    """).fetchone()

    if last:
        print("Last evaluation UTC:", last["observed_at"])

    print("\n===== RECORD CHANGE HISTORY =====")

    rows = db.execute("""
        SELECT * FROM record_events
        WHERE event_type != 'INITIAL BASELINE'
        ORDER BY id DESC LIMIT 100
    """).fetchall()

    if not rows:
        print("No changes since initial baseline.")

    for r in rows:
        print("\nEvent:", r["event_type"])
        print("Detected:", r["detected_at"])
        print("Scope:", r["scope"])
        print("Category:", r["category"])

        if r["previous_evidence"]:
            print("PREVIOUS RECORD")

            for item in json.loads(r["previous_evidence"]):
                print(item)

        print("NEW RECORD")

        for item in json.loads(r["new_evidence"]):
            print(item)

    db.close()

    print("\n===== END OF BNSN RECORD HISTORY =====")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--update", action="store_true"
    )
    args = parser.parse_args()

    if args.update:
        update()
    else:
        report()
