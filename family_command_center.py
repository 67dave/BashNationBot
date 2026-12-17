"""Lightweight BNSN family battlefield command center."""

import asyncio
import json
import sqlite3
import logging

from pathlib import Path
from contextlib import closing
from datetime import datetime, timezone

import discord
from discord import app_commands

import around_the_league as atl
import live_threat_intelligence as lt
import opponent_commands as oc

ROOT = Path(__file__).resolve().parent
HOME = "#YOURCLANTAG"

CLANS = {
    "#YOURCLANTAG": "BashNation",
    "#FAMILYCLAN_2": "Mad RaM",
    "#FAMILYCLAN_3": "I Hawks",
    "#FAMILYCLAN_4": "The Shadow Gate",
    "#FAMILYCLAN_5": "Bash CWL"
}

SPECIAL = "#FAMILYCLAN_5"

CHOICES = [
    app_commands.Choice(name=name, value=tag)
    for tag, name in CLANS.items()
]


def collect():
    now = datetime.now(timezone.utc)
    season = now.astimezone(
        atl.EASTERN
    ).strftime("%Y-%m")

    records = {tag: [] for tag in CLANS}
    issues = {tag: [] for tag in CLANS}

    sources = [
        (
            ROOT / "data/clan.db",
            set(CLANS)-{SPECIAL}
        ),
        (
            ROOT / "data/special/bash_cwl.db",
            {SPECIAL}
        )
    ]

    for path, allowed in sources:
        try:
            with closing(sqlite3.connect(
                path.as_uri()+"?mode=ro",
                uri=True,
                timeout=15
            )) as db:

                db.row_factory = sqlite3.Row

                rows = db.execute("""
                    SELECT *
                    FROM family_wars
                    WHERE substr(season,1,7)=?
                    AND state IN (
                        'inWar', 'preparation'
                    )
                    ORDER BY round_number
                """, (season,)).fetchall()

                for row in rows:
                    try:
                        war = json.loads(row["raw_json"])

                        sides = [
                            war["clan"],
                            war["opponent"]
                        ]

                        tags = {
                            side["tag"] for side in sides
                        }

                        tracked = tags.intersection(
                            allowed
                        )

                        if not tracked:
                            continue

                        if war["state"] != row["state"]:
                            raise ValueError(
                                "State mismatch"
                            )

                        end = atl.timestamp(
                            war["endTime"]
                        )

                        start = atl.timestamp(
                            war["startTime"]
                        )

                        observed = atl.timestamp(
                            row["observed_at"]
                        )

                        age = (
                            now-observed
                        ).total_seconds()

                        fresh = 0 <= age <= 900

                        for tag in tracked:
                            own = next(
                                s for s in sides
                                if s["tag"] == tag
                            )

                            enemy = next(
                                s for s in sides
                                if s["tag"] != tag
                            )

                            item = {
                                "tag": tag,
                                "enemy": enemy["name"],
                                "round": row["round_number"],
                                "state": war["state"],
                                "start": start,
                                "end": end,
                                "observed": observed,
                                "fresh": fresh,
                                "assessment": None
                            }

                            if (
                                war["state"] == "inWar"
                                and fresh
                                and end > now
                            ):
                                report = {
                                    "family": [tag],
                                    "players": {},
                                    "timing_players": {}
                                }

                                item["assessment"] = (
                                    lt.assess(
                                        row, report, now
                                    )
                                )

                            records[tag].append(item)

                    except Exception as exc:
                        logging.warning(
                            "Family command war %s: %s",
                            row["war_tag"], exc
                        )

                        for tag in allowed:
                            issues[tag].append(
                                "Some war records could "
                                "not be verified."
                            )

        except Exception:
            logging.exception(
                "Family command archive unavailable"
            )

            for tag in allowed:
                issues[tag].append(
                    "War archive unavailable."
                )

    return records, issues, now


def deadline(dt):
    eastern = dt.astimezone(atl.EASTERN)
    stamp = int(dt.timestamp())

    return (
        eastern.strftime(
            "%b %d, %I:%M %p %Z"
        )
        + f" | <t:{stamp}:R>"
    )


def active_record(items):
    live = [
        item for item in items
        if item["state"] == "inWar"
    ]

    if len(live) != 1:
        return None

    return live[0]


def status(item, now):
    if item["end"] <= now:
        return "Deadline passed; awaiting confirmation."

    if not item["fresh"]:
        return "STALE: live assessment withheld."

    if item["state"] == "preparation":
        if item["start"] <= now:
            return "Start passed; awaiting live confirmation."

        return "Preparation"

    return "Live"


def family_live():
    records, issues, now = collect()

    result = oc.embed(
        "BNSN | Family Battlefield Command Center",
        "Current CWL battlefield status.\n"
        "Family clans followed by special-interest coverage."
    )

    for tag, name in CLANS.items():
        title = name

        if tag == SPECIAL:
            title = "Special Interest | " + name

        item = active_record(records[tag])

        if item is None:
            live_count = sum(
                w["state"] == "inWar"
                for w in records[tag]
            )

            lines = [
                "Multiple live records; review required."
                if live_count > 1
                else "No verified active war."
            ]

        else:
            lines = [
                f"Round {item['round']} vs "
                f"{oc.safe(item['enemy'])}",
                "Ends: " + deadline(item["end"])
            ]

            w = item["assessment"]

            if w:
                lines.extend([
                    f"**{w['stars']} - "
                    f"{w['enemy_stars']} stars**",
                    f"Destruction: "
                    f"{w['destruction']:.2f}% - "
                    f"{w['enemy_destruction']:.2f}%",
                    f"Attacks left: {w['remaining']} - "
                    f"{w['enemy_remaining']}",
                    f"Star ceilings: {w['maximum']} - "
                    f"{w['enemy_maximum']}",
                    w["outlook"],
                    "Observed: <t:"
                    + str(int(
                        item["observed"].timestamp()
                    )) + ":R>"
                ])
            else:
                lines.append(status(item, now))

        lines.extend(sorted(set(issues[tag])))

        oc.field(result, title, lines)

    return result


def schedule():
    records, issues, now = collect()

    result = oc.embed(
        "BNSN | Family War Schedule",
        "Known CWL deadlines in Eastern time.\n"
        "Unreleased rounds are not estimated."
    )

    ordered = sorted(
        [
            item
            for items in records.values()
            for item in items
        ],
        key=lambda item: item["end"]
    )

    for item in ordered[:20]:
        name = CLANS[item["tag"]]

        if item["tag"] == SPECIAL:
            name += " (Special Interest)"

        oc.field(
            result,
            f"{name} | Round {item['round']}",
            [
                "vs " + oc.safe(item["enemy"]),
                status(item, now),
                "Ends: " + deadline(item["end"])
            ]
        )

    if len(ordered) > 20:
        oc.field(
            result, "Additional records",
            ["Later deadlines omitted."]
        )

    unavailable = [
        name for tag, name in CLANS.items()
        if not records[tag] or issues[tag]
    ]

    if unavailable:
        oc.field(
            result, "Coverage notice",
            [
                "Incomplete or unavailable coverage:",
                ", ".join(unavailable)
            ]
        )

    if not ordered:
        oc.field(
            result, "Schedule",
            ["No known unfinished CWL wars."]
        )

    return result


def remaining(tag=HOME):
    records, issues, now = collect()

    result = oc.embed(
        "BNSN | Remaining Attackers",
        "**" + oc.safe(CLANS[tag]) + "**"
    )

    item = active_record(records[tag])

    if item is None:
        oc.field(
            result, "Status",
            ["No unique verified active war."]
        )
        return result

    w = item["assessment"]

    oc.field(result, "Current battlefield", [
        f"Round {item['round']} vs "
        f"{oc.safe(item['enemy'])}",
        "Ends: " + deadline(item["end"])
    ])

    if not w:
        oc.field(
            result, "Status",
            [status(item, now)]
        )
        return result

    oc.field(result, "Score and outlook", [
        f"{w['stars']} - {w['enemy_stars']} stars",
        f"Attacks remaining: {w['remaining']} - "
        f"{w['enemy_remaining']}",
        w["outlook"]
    ])

    players = sorted(
        w["own_attackers"],
        key=lambda p: (
            p.get("mapPosition", 999),
            p["tag"]
        )
    )

    lines = [
        f"{p.get('mapPosition', '?')}. "
        f"{oc.safe(p['name'])} | "
        f"TH{p['townhallLevel']}"
        for p in players
    ]

    if not lines:
        lines = ["All attacks completed."]

    for offset in range(0, len(lines), 10):
        oc.field(
            result,
            f"Our remaining attackers "
            f"({w['remaining']} total)",
            lines[offset:offset+10]
        )

    enemies = [
        f"{oc.safe(p['name'])} | TH{p['th']}"
        for p in w["threats"]
    ] or ["All attacks completed."]

    for offset in range(0, len(enemies), 10):
        oc.field(
            result,
            f"Opponent attackers "
            f"({w['enemy_remaining']} total)",
            enemies[offset:offset+10]
        )

    oc.field(result, "Data confidence", [
        "Observed: <t:"
        + str(int(item["observed"].timestamp()))
        + ":R>",
        "Provisional live archive."
    ] + sorted(set(issues[tag])))

    return result


def register(group):
    names = {
        "family-live", "schedule", "remaining"
    }

    existing = {
        command.name
        for command in group.commands
    }

    if names.intersection(existing):
        raise RuntimeError(
            "Family command name collision."
        )

    if len(existing)+len(names) > 25:
        raise RuntimeError(
            "Discord war command limit exceeded."
        )

    async def respond(
        interaction, builder, public, *args
    ):
        await interaction.response.defer(
            ephemeral=not public,
            thinking=True
        )

        try:
            result = await asyncio.to_thread(
                builder, *args
            )
        except Exception:
            logging.exception(
                "Family command unavailable"
            )

            result = oc.embed(
                "BNSN | Command Center",
                "Verified battlefield data unavailable."
            )

        await interaction.followup.send(
            embed=result,
            ephemeral=not public,
            allowed_mentions=(
                discord.AllowedMentions.none()
            )
        )

    @group.command(
        name="family-live",
        description="View all family CWL battlefields"
    )
    async def family_live_command(
        interaction: discord.Interaction,
        public: bool = False
    ):
        await respond(
            interaction, family_live, public
        )

    @group.command(
        name="schedule",
        description="View upcoming family CWL deadlines"
    )
    async def schedule_command(
        interaction: discord.Interaction,
        public: bool = False
    ):
        await respond(
            interaction, schedule, public
        )

    @group.command(
        name="remaining",
        description="View players with CWL attacks left"
    )
    @app_commands.choices(clan=CHOICES)
    async def remaining_command(
        interaction: discord.Interaction,
        clan: str = HOME,
        public: bool = False
    ):
        await respond(
            interaction, remaining, public, clan
        )


if __name__ == "__main__":
    group = app_commands.Group(
        name="war",
        description="Offline registration test"
    )

    register(group)

    assert len(group.commands) == 3

    tests = [
        ("family-live", family_live()),
        ("schedule", schedule())
    ]

    tests.extend(
        (name, remaining(tag))
        for tag, name in CLANS.items()
    )

    for name, result in tests:
        assert len(result) <= 6000
        assert len(result.fields) <= 25

        for field in result.fields:
            assert len(field.name) <= 256
            assert len(field.value) <= 1024

        print(
            "PASS:", name,
            "| Embed characters:", len(result)
        )

        print(result.title)
        print(result.description)

        for field in result.fields:
            print(field.name)
            print(field.value)

        print()

    print(
        "===== FAMILY COMMAND CENTER "
        "TESTS PASSED ====="
    )
