import daily_recognition
"""BNSN Daily Discord Newsroom."""

import json
import sqlite3

from pathlib import Path
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

import discord
import live_feed
import family_feed
import battlefield_intelligence as battlefield

BASE = Path(__file__).resolve().parent
DB = BASE / "data/clan.db"

EASTERN = ZoneInfo("America/New_York")
GREEN = 0x39FF14


def connect():
    return sqlite3.connect(
        DB.as_uri() + "?mode=ro",
        uri=True,
        timeout=10
    )


def safe(value):
    return live_feed.safe(value)


def local_time(value):
    return value.astimezone(EASTERN).strftime(
        "%a %I:%M %p ET"
    )


def load_home():
    registry = json.loads(
        (BASE / "family_clans.json").read_text()
    )

    tag = next(
        item["tag"] for item in registry
        if item["role"] == "home"
    )

    results = []

    with connect() as db:

        rows = db.execute("""
            SELECT war_id, war_type, raw_json,
                   updated_at
            FROM wars
            WHERE state IN ('inWar', 'warEnded')
        """).fetchall()

    for war_id, kind, raw, observed in rows:

        war = json.loads(raw)

        own, enemy = live_feed.commentary.sides(
            war, tag
        )

        if own.get("tag") != tag:
            continue

        results.append({
            "war_tag": war_id,
            "clan_tag": tag,
            "clan_name": own["name"],
            "role": "home",
            "round": None,
            "kind": kind,
            "state": war["state"],
            "start": war["startTime"],
            "end": war["endTime"],
            "observed": observed,
            "war": war
        })

    return results


def build(start=None, end=None):

    end = end or datetime.now(timezone.utc)
    start = start or end - timedelta(hours=24)

    if start >= end:
        raise ValueError("Invalid reporting period.")

    embed = discord.Embed(
        title="📰 BNSN DAILY",
        description=(
            "**YOUR CLAN. YOUR STORIES. YOUR NETWORK.**\n\n"
            f"{local_time(start)} — {local_time(end)}"
        ),
        color=GREEN,
        timestamp=end
    )

    def add(name, lines):

        chosen = []

        for line in lines:

            candidate = "\n\n".join(
                chosen + [line]
            )

            if (
                len(candidate) <= 1000
                and len(embed) + len(name)
                + len(candidate) <= 5800
            ):
                chosen.append(line)

        if chosen and len(embed.fields) < 25:

            embed.add_field(
                name=name,
                value="\n\n".join(chosen),
                inline=False
            )

    items = load_home() + family_feed.load_wars()

    live = []
    finals = []
    upcoming = []
    spotlights = []
    skipped = 0

    role_order = {
        "home": 0,
        "family_main": 1,
        "affiliate": 2
    }

    items.sort(
        key=lambda item: (
            role_order.get(item["role"], 9),
            item["clan_name"],
            item["end"]
        )
    )

    seen = set()

    for item in items:

        try:

            state = item["state"]

            if state not in ("inWar", "warEnded"):
                continue

            deadline = live_feed.commentary.parse_time(
                item["end"]
            )

            observed = datetime.fromisoformat(
                item["observed"]
            )

            if observed > end:
                continue

            if state == "warEnded":

                if not start <= deadline <= end:
                    continue

            else:

                if deadline <= end:
                    continue

            key = (
                item["clan_tag"],
                item["end"],
                state
            )

            if key in seen:
                continue

            kind = item.get("kind", "CWL")

            report = live_feed.analyze(
                item["war"],
                kind,
                item["clan_tag"]
            )

            own = report["own"]
            enemy = report["enemy"]

            if (
                len(report["ours"]) != own["attacks"]
                or len(report["theirs"]) != enemy["attacks"]
            ):
                raise ValueError("Incomplete attack history")

            seen.add(key)

            name = safe(own["name"])
            opponent = safe(enemy["name"])

            if item["role"] == "family_main":
                name += " (Main family clan)"

            score = (
                f"**{name} {own['stars']}–"
                f"{enemy['stars']} {opponent}**"
            )

            allowance = item["war"].get(
                "attacksPerMember",
                1 if kind.upper() == "CWL" else 2
            )

            used = len(report["ours"])
            total = allowance * len(own["members"])

            triples = sum(
                a["stars"] == 3
                for a in report["ours"]
            )

            if state == "warEnded":

                a = (
                    own["stars"],
                    own["destructionPercentage"]
                )

                b = (
                    enemy["stars"],
                    enemy["destructionPercentage"]
                )

                result = (
                    "VICTORY" if a > b
                    else "DEFEAT" if a < b
                    else "DRAW"
                )

                finals.append(
                    f"{score}\n"
                    f"{result} | {used}/{total} attacks "
                    f"| {triples} triples"
                )

                events = battlefield.analyze(report)

                for event in events:

                    if event["side"] != "ours":
                        continue

                    category = event["category"]

                    priority = {
                        "Comeback": 1,
                        "Giant Slayer": 2,
                        "Revenge attack": 3
                    }.get(category)

                    if priority:

                        spotlights.append((
                            priority,
                            f"{safe(event['message'])} "
                            f"({safe(own['name'])})"
                        ))

            else:

                age = (end - observed).total_seconds()

                freshness = (
                    "LIVE" if 0 <= age <= 900
                    else "LAST RECORDED — STALE"
                )

                outlook = battlefield.outlook(
                    report, allowance, state
                )

                live.append(
                    f"{score}\n"
                    f"{freshness} | "
                    f"{outlook['ours']['remaining']} "
                    "attacks remaining"
                )

                upcoming.append((
                    deadline,
                    f"**{name}** — "
                    f"{local_time(deadline)}"
                ))

        except Exception:
            skipped += 1

    with connect() as db:

        stories = db.execute("""
            SELECT headline, narrative
            FROM newsroom_stories
            WHERE discovered_at >= ?
              AND discovered_at <= ?
            ORDER BY priority DESC,
                     discovered_at DESC
            LIMIT 3
        """, (
            start.isoformat(),
            end.isoformat()
        )).fetchall()

    add(
        "🏆 Top story",
        [
            f"**{safe(headline)[:180]}**\n"
            f"{safe(narrative)[:650]}\n"
            "Newly archived home-clan story."
            for headline, narrative in stories[:1]
        ]
    )

    add(
        "⚔️ Around the Battlefield",
        live or ["No active wars available."]
    )

    add(
        "🏁 Final Results",
        finals or ["No finalized wars in this period."]
    )

    spotlights.sort(key=lambda row: row[0])

    add(
        "🌟 Player & Battlefield Spotlight",
        list(dict.fromkeys(
            message for _, message in spotlights
        ))[:5]
    )

    add(
        "🌅 Looking Ahead",
        [
            message
            for _, message in sorted(upcoming)
        ] or ["No upcoming war deadlines recorded."]
    )


    sections = (
        ("📈 Power Watch", daily_recognition.power_watch),
        ("🤝 Clan Pulse", daily_recognition.clan_pulse),
        ("📚 Record Book", daily_recognition.record_book)
    )

    for title, generator in sections:

        try:
            add(title, generator(start, end))

        except Exception as exc:
            add(title, [
                "Recognition data temporarily unavailable."
            ])
            print(f"{title}: {exc}")

    if skipped:

        add(
            "Data coverage note",
            [f"{skipped} incomplete or invalid "
             "war records excluded."]
        )

    embed.set_footer(
        text="BNSN | Every attack tells a story. "
             "Every contribution matters."
    )

    return embed
