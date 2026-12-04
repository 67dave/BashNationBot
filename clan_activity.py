import sqlite3
import json
import os
import argparse
from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from collections import defaultdict

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

DB = ROOT / "data/clan.db"
CLAN = os.environ["CLAN_TAG"]
TZ = ZoneInfo("America/New_York")

ACTIVE_TYPES = (
    "war_attack",
    "attack_wins",
    "donated",
    "received"
)


def parse_time(value):
    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    ).astimezone(TZ)


def connect():
    db = sqlite3.connect(DB, timeout=30)
    db.row_factory = sqlite3.Row
    return db


def initialize(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS activity_evidence (
        evidence_key TEXT PRIMARY KEY,
        player_tag TEXT NOT NULL,
        player_name TEXT NOT NULL,
        category TEXT NOT NULL,
        amount INTEGER NOT NULL,
        interval_start TEXT NOT NULL,
        interval_end TEXT NOT NULL,
        activity_date TEXT,
        certainty TEXT NOT NULL
    );

    CREATE INDEX IF NOT EXISTS
        activity_evidence_player_date
    ON activity_evidence (
        player_tag, activity_date
    );

    CREATE TABLE IF NOT EXISTS activity_baselines (
        source TEXT NOT NULL,
        subject TEXT NOT NULL,
        observed_at TEXT NOT NULL,
        raw_json TEXT NOT NULL,
        PRIMARY KEY (source, subject)
    );

    CREATE TABLE IF NOT EXISTS activity_cursors (
        source TEXT PRIMARY KEY,
        last_rowid INTEGER NOT NULL
    );
    """)


def evidence(db, key, tag, name, category,
             amount, start, end):

    if amount <= 0:
        return

    first = parse_time(start)
    last = parse_time(end)

    if first > last:
        return

    same_day = first.date() == last.date()

    day = (
        last.date().isoformat()
        if same_day else None
    )

    certainty = (
        "same_day"
        if same_day
        else "cross_day"
    )

    db.execute("""
        INSERT OR IGNORE INTO activity_evidence
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        key, tag, name, category, amount,
        start, end, day, certainty
    ))


def baseline(db, source, subject):
    return db.execute("""
        SELECT observed_at, raw_json
        FROM activity_baselines
        WHERE source=? AND subject=?
    """, (source, subject)).fetchone()


def save_baseline(db, source, subject,
                  observed, raw):

    db.execute("""
        INSERT INTO activity_baselines
        VALUES (?, ?, ?, ?)
        ON CONFLICT(source, subject)
        DO UPDATE SET
            observed_at=excluded.observed_at,
            raw_json=excluded.raw_json
    """, (
        source, subject, observed,
        json.dumps(raw)
    ))


def compare_counter(db, key, member, old,
                    field, category, start, end):

    a = old.get(field)
    b = member.get(field)

    if not isinstance(a, int):
        return

    if not isinstance(b, int):
        return

    # Never interpret a counter reset as activity.
    if b <= a:
        return

    evidence(
        db, key + ":" + field,
        member["tag"],
        member.get("name", member["tag"]),
        category, b-a, start, end
    )


def roster_members(raw):
    if isinstance(raw, list):
        return raw

    if isinstance(raw, dict):
        for key in ("items", "memberList", "members"):
            if isinstance(raw.get(key), list):
                return raw[key]

    raise ValueError("Unsupported roster format")


def process_roster(db, row):

    raw = json.loads(row["raw_json"])

    current = {
        m["tag"]: m
        for m in roster_members(raw)
    }

    observed = row["observed_at"]

    previous = baseline(
        db, "roster", CLAN
    )

    if previous:

        old = json.loads(previous["raw_json"])

        for tag, member in current.items():

            if tag not in old:
                continue

            key = (
                f"roster:{tag}:{observed}"
            )

            for field, category in (
                ("donations", "donated"),
                ("donationsReceived", "received")
            ):

                compare_counter(
                    db, key, member, old[tag],
                    field, category,
                    previous["observed_at"],
                    observed
                )

    save_baseline(
        db, "roster", CLAN,
        observed, current
    )


def process_player(db, row):

    player = json.loads(row["raw_json"])
    tag = row["player_tag"]
    observed = row["observed_at"]

    player.setdefault("tag", tag)

    previous = baseline(
        db, "player", tag
    )

    if previous:

        old = json.loads(previous["raw_json"])

        old_clan = (old.get("clan") or {}).get("tag")
        new_clan = (player.get("clan") or {}).get("tag")

        if old_clan == CLAN and new_clan == CLAN:

            for field, category in (
                ("attackWins", "attack_wins"),
                ("clanCapitalContributions",
                 "capital_contributions"),
                ("expLevel", "experience_gains")
            ):

                compare_counter(
                    db,
                    f"profile:{tag}:{observed}",
                    player, old,
                    field, category,
                    previous["observed_at"],
                    observed
                )

    save_baseline(
        db, "player", tag,
        observed, player
    )


def process_war(db, row):

    war = json.loads(row["raw_json"])
    war_id = row["war_id"]
    observed = row["observed_at"]

    own = next(
        (
            team for team in (
                war.get("clan", {}),
                war.get("opponent", {})
            )
            if team.get("tag") == CLAN
        ),
        None
    )

    if own is None:
        return

    previous = baseline(
        db, "war", war_id
    )

    seen = set(
        json.loads(previous["raw_json"])
        if previous else []
    )

    start_time = war.get("startTime")

    if not start_time:
        return

    battle_start = datetime.strptime(
        start_time,
        "%Y%m%dT%H%M%S.%fZ"
    ).replace(tzinfo=timezone.utc).isoformat()

    lower = (
        previous["observed_at"]
        if previous else battle_start
    )

    if parse_time(lower) < parse_time(battle_start):
        lower = battle_start

    for member in own.get("members", []):

        for attack in member.get("attacks", []):

            order = str(attack["order"])

            if order in seen:
                continue

            evidence(
                db,
                f"war:{war_id}:{order}",
                member["tag"],
                member["name"],
                "war_attack", 1,
                lower, observed
            )

            seen.add(order)

    save_baseline(
        db, "war", war_id,
        observed, sorted(seen)
    )


def consume(db, source, query,
            parameters, processor):

    cursor = db.execute("""
        SELECT last_rowid
        FROM activity_cursors
        WHERE source=?
    """, (source,)).fetchone()

    last = cursor[0] if cursor else 0

    count = 0

    for row in db.execute(
        query, (last, *parameters)
    ).fetchall():

        processor(db, row)

        last = row["source_id"]
        count += 1

    db.execute("""
        INSERT INTO activity_cursors
        VALUES (?, ?)
        ON CONFLICT(source)
        DO UPDATE SET
            last_rowid=excluded.last_rowid
    """, (source, last))

    return count


def collect():

    with connect() as db:

        initialize(db)

        db.execute("BEGIN IMMEDIATE")

        counts = {}

        counts["roster"] = consume(
            db, "roster", """
            SELECT rowid AS source_id, *
            FROM clan_roster_history
            WHERE rowid > ?
              AND clan_tag = ?
            ORDER BY rowid
            """, (CLAN,), process_roster
        )

        counts["profiles"] = consume(
            db, "profiles", """
            SELECT rowid AS source_id, *
            FROM player_profile_history
            WHERE rowid > ?
            ORDER BY rowid
            """, (), process_player
        )

        counts["wars"] = consume(
            db, "wars", """
            SELECT rowid AS source_id, *
            FROM war_observations
            WHERE rowid > ?
            ORDER BY rowid
            """, (), process_war
        )

        total = db.execute("""
            SELECT COUNT(*) FROM activity_evidence
        """).fetchone()[0]

    print(
        datetime.now(TZ).isoformat(),
        "| Processed:", counts,
        "| Evidence records:", total
    )


def report(month):

    from datetime import date, timedelta

    print("\nBASH NATION | CLAN PULSE")
    print("=" * 55)
    print("Month:", month)
    print("Generated:", datetime.now(TZ))
    print("Timezone: America/New_York")

    with connect() as db:

        initialize(db)

        members_row = db.execute("""
            SELECT raw_json, observed_at
            FROM clan_roster_history
            WHERE clan_tag=?
            ORDER BY observed_at DESC
            LIMIT 1
        """, (CLAN,)).fetchone()

        members = roster_members(
            json.loads(members_row["raw_json"])
        )

        current = {
            m["tag"]: m
            for m in members
        }

        print("\nRoster updated:",
              members_row["observed_at"])

        days = defaultdict(set)
        totals = defaultdict(lambda: defaultdict(int))
        ambiguous = defaultdict(int)

        for row in db.execute("""
            SELECT * FROM activity_evidence
        """):

            tag = row["player_tag"]
            category = row["category"]

            first = parse_time(row["interval_start"])
            last = parse_time(row["interval_end"])

            first_month = first.strftime("%Y-%m")
            last_month = last.strftime("%Y-%m")

            if first_month == last_month == month:

                totals[tag][category] += row["amount"]

            if category not in ACTIVE_TYPES:
                continue

            if row["activity_date"]:

                if row["activity_date"].startswith(month):
                    days[tag].add(row["activity_date"])

            elif first_month <= month <= last_month:

                ambiguous[tag] += 1

        print("\n===== DAILY ACTIVITY =====")

        ranked = sorted(
            current,
            key=lambda t: (
                -len(days[t]),
                current[t].get("name", "").casefold()
            )
        )

        for tag in ranked:

            active = sorted(days[tag])

            longest = streak = 0
            previous = None

            for value in active:

                day = date.fromisoformat(value)

                if previous and day == previous + timedelta(days=1):
                    streak += 1
                else:
                    streak = 1

                longest = max(longest, streak)
                previous = day

            print(
                current[tag]["name"],
                "| Active days:", len(active),
                "| Longest streak:", longest,
                "| Uncertain intervals:", ambiguous[tag]
            )

            print(
                "  Dates:",
                ", ".join(active) or "None confirmed"
            )

        print("\n===== CURRENT DONATION LEADERS =====")

        for member in sorted(
            members,
            key=lambda m: m.get("donations", 0),
            reverse=True
        )[:15]:

            tag = member["tag"]

            print(
                member["name"],
                "| Current counter:",
                member.get("donations", "N/A"),
                "| Tracked increase:",
                totals[tag]["donated"],
                "| Received increase:",
                totals[tag]["received"]
            )

        print(
            "\nRecorded donation increases:",
            sum(
                totals[tag]["donated"]
                for tag in totals
            )
        )

        print("\n===== RECENT PLAYER PROGRESSION =====")

        gains = defaultdict(int)

        for row in db.execute("""
            SELECT player_tag, player_name,
                   category, item,
                   previous_level, new_level,
                   detected_at
            FROM player_upgrade_history
            ORDER BY detected_at DESC
        """):

            if parse_time(row["detected_at"]).strftime("%Y-%m") != month:
                continue

            gain = (
                row["new_level"]
                - row["previous_level"]
            )

            if row["item"] != "Experience Level":
                gains[row["player_name"]] += gain

            print(
                row["player_name"],
                "|", row["category"],
                "|", row["item"],
                "|", row["previous_level"],
                "->", row["new_level"]
            )

        print("\n===== PROGRESSION LEADERS =====")

        for name, amount in sorted(
            gains.items(),
            key=lambda item: -item[1]
        ):

            print(name, "| Level gains:", amount)

        print("\n===== CLAN PARTICIPATION =====")

        confirmed = [
            tag for tag in current if days[tag]
        ]

        print("Current clan accounts:", len(current))
        print("Accounts with confirmed activity:",
              len(confirmed))

        print("Confirmed player-days:",
              sum(len(days[t]) for t in current))

        print(
            "\nNOTE: No detected activity does not "
            "establish inactivity."
        )

        print(
            "Donation increases are observed lower "
            "bounds, not complete lifetime totals."
        )


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--report", action="store_true"
    )

    parser.add_argument(
        "--month",
        default=datetime.now(TZ).strftime("%Y-%m")
    )

    args = parser.parse_args()

    if args.report:
        report(args.month)
    else:
        collect()
