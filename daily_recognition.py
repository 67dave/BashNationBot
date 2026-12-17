"""Period-based recognition for BNSN Daily."""

import json
import sqlite3

from collections import defaultdict
from pathlib import Path
from datetime import datetime

import live_feed

BASE = Path(__file__).resolve().parent

MAIN = BASE / "data/clan.db"
FAMILY = BASE / "data/family/players.db"
RECORDS = BASE / "data/records/record_history.db"

CLANS = {
    "#YOURCLANTAG": "#BashNation",
    "#FAMILYCLAN_2": "Mad RaM",
    "#FAMILYCLAN_3": "I Hawks",
    "#FAMILYCLAN_4": "The Shadow Gate"
}


def connect(path):

    return sqlite3.connect(
        path.as_uri() + "?mode=ro",
        uri=True,
        timeout=15
    )


def safe(value):
    return live_feed.safe(value)


def timestamp(value):
    return datetime.fromisoformat(value)


def power_watch(start, end):

    players = defaultdict(
        lambda: {"events": 0, "levels": 0}
    )

    with connect(MAIN) as db:

        rows = db.execute("""
            SELECT player_tag, player_name,
                   previous_level, new_level,
                   detected_at
            FROM player_upgrade_history
            WHERE detected_at > ?
              AND detected_at <= ?
        """, (
            start.isoformat(),
            end.isoformat()
        )).fetchall()

    for tag, name, old, new, detected in rows:

        if new > old:

            key = ("#YOURCLANTAG", tag, name)

            players[key]["events"] += 1
            players[key]["levels"] += new - old

    with connect(FAMILY) as db:

        rows = db.execute("""
            SELECT clan_tag, player_tag,
                   player_name, old_level,
                   new_level, detected_at
            FROM upgrades
            WHERE detected_at > ?
              AND detected_at <= ?
        """, (
            start.isoformat(),
            end.isoformat()
        )).fetchall()

    for clan, tag, name, old, new, detected in rows:

        if clan in CLANS and new > old:

            key = (clan, tag, name)

            players[key]["events"] += 1
            players[key]["levels"] += new - old

    if not players:
        return ["No new upgrades detected in this period."]

    levels = sum(
        p["levels"] for p in players.values()
    )

    events = sum(
        p["events"] for p in players.values()
    )

    lines = [
        f"**{events} upgrade observations** | "
        f"**{levels} levels gained**"
    ]

    ranked = sorted(
        players.items(),
        key=lambda row: -row[1]["levels"]
    )

    for (clan, tag, name), stats in ranked[:5]:

        lines.append(
            f"**{safe(name)}** "
            f"({safe(CLANS[clan])}) — "
            f"+{stats['levels']} levels"
        )

    lines.append(
        "Upgrade detection times may differ "
        "from actual completion times."
    )

    return lines


def roster_members(raw):

    data = json.loads(raw)

    if isinstance(data, dict):
        data = data.get(
            "memberList", data.get("items", [])
        )

    return {
        member["tag"]: member
        for member in data
        if "tag" in member
    }


def clan_pulse(start, end):

    donations = defaultdict(int)
    arrivals = {}

    for clan, name in CLANS.items():

        path = MAIN if clan == "#YOURCLANTAG" else FAMILY

        table = (
            "clan_roster_history"
            if clan == "#YOURCLANTAG"
            else "roster_history"
        )

        with connect(path) as db:

            rows = db.execute(
                f"""
                SELECT observed_at, raw_json
                FROM {table}
                WHERE clan_tag=?
                  AND observed_at <= ?
                ORDER BY observed_at
                """,
                (clan, end.isoformat())
            ).fetchall()

        previous = None
        previous_time = None

        for observed, raw in rows:

            current = roster_members(raw)
            observed_time = timestamp(observed)

            if previous is not None:

                if start < observed_time <= end:

                    for tag in current.keys() - previous.keys():

                        arrivals[(clan, tag)] = (
                            current[tag].get("name", tag)
                        )

                    if previous_time >= start:

                        for tag in current.keys() & previous.keys():

                            old = previous[tag].get("donations")
                            new = current[tag].get("donations")

                            if (
                                isinstance(old, int)
                                and isinstance(new, int)
                                and new > old
                            ):

                                key = (
                                    clan, tag,
                                    current[tag].get("name", tag)
                                )

                                donations[key] += new - old

            previous = current
            previous_time = observed_time

    lines = []

    if donations:

        lines.append(
            f"**{sum(donations.values()):,} observed "
            "donations** across covered clans."
        )

        ranked = sorted(
            donations.items(),
            key=lambda row: -row[1]
        )

        for (clan, tag, name), total in ranked[:5]:

            lines.append(
                f"**{safe(name)}** "
                f"({safe(CLANS[clan])}) — "
                f"{total:,} donations"
            )

    else:
        lines.append(
            "No qualifying donation increases detected."
        )

    with connect(MAIN) as db:

        active = db.execute("""
            SELECT COUNT(DISTINCT player_tag)
            FROM activity_evidence
            WHERE amount > 0
              AND interval_start >= ?
              AND interval_end <= ?
        """, (
            start.isoformat(),
            end.isoformat()
        )).fetchone()[0]

    lines.append(
        f"**{active} home-clan accounts** "
        "with recorded activity evidence."
    )

    if arrivals:

        lines.append("**Newly observed clan members:**")

        for (clan, tag), name in list(arrivals.items())[:5]:

            lines.append(
                f"{safe(name)} — {safe(CLANS[clan])}"
            )

    lines.append(
        "Observation-based totals; "
        "not complete login or donation histories."
    )

    return lines


def record_book(start, end):

    with connect(RECORDS) as db:

        rows = db.execute("""
            SELECT event_type, scope, category
            FROM record_events
            WHERE detected_at > ?
              AND detected_at <= ?
              AND event_type IN (
                  'RECORD BROKEN',
                  'PERSONAL BEST'
              )
            ORDER BY detected_at DESC
        """, (
            start.isoformat(),
            end.isoformat()
        )).fetchall()

    if not rows:
        return ["No newly detected record improvements."]

    # Public family coverage only.
    # Personal and combined scopes need further
    # ownership and evidence validation.

    allowed = [
        row for row in rows
        if row[1].startswith("CLAN ")
        and any(
            tag in row[1]
            for tag in CLANS
        )
    ]

    if not allowed:
        return [
            "No newly detected clan records "
            "eligible for this public edition."
        ]

    lines = []

    for event, scope, category in allowed[:5]:

        lines.append(
            f"**{safe(event)}** — "
            f"{safe(category)} | {safe(scope)}"
        )

    return lines
