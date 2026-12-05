import exceptional_events
import json
import logging
import sqlite3

from pathlib import Path
from datetime import datetime, timezone

import discord
from discord.ext import tasks
from discord import app_commands

import commentary

DB = Path(__file__).resolve().parent / "data" / "clan.db"

log = logging.getLogger("live_feed")

GREEN = 0x39FF14
ATTACK_THRESHOLD = 2
MIN_INTERVAL = 300


def now():
    return datetime.now(timezone.utc)


def connect():
    return sqlite3.connect(DB, timeout=10)


def initialize():

    with connect() as db:

        db.executescript("""
            CREATE TABLE IF NOT EXISTS live_channels (
                guild_id TEXT PRIMARY KEY,
                channel_id TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS live_progress (
                guild_id TEXT NOT NULL,
                war_id TEXT NOT NULL,
                last_order INTEGER NOT NULL,
                last_post TEXT NOT NULL,
                PRIMARY KEY (guild_id, war_id)
            );

            CREATE TABLE IF NOT EXISTS live_events (
                guild_id TEXT NOT NULL,
                war_id TEXT NOT NULL,
                event TEXT NOT NULL,
                sent_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, war_id, event)
            );
        """)


def safe(name):
    text = str(name)
    text = text.replace("\r", " ").replace("\n", " ")
    text = discord.utils.escape_markdown(text)
    text = text.replace("\\#", "#")
    return discord.utils.escape_mentions(text)


def plural(count, word):
    return word if count == 1 else word + "s"


def analyze(war, kind, clan_tag):

    own, enemy = commentary.sides(war, clan_tag)

    if own["tag"] != clan_tag:
        raise ValueError("Clan orientation mismatch.")

    names = {}
    attacks = []

    for side, team in (
        ("ours", own),
        ("theirs", enemy)
    ):

        for member in team.get("members", []):

            names[member["tag"]] = member["name"]

            for attack in member.get("attacks", []):

                attacks.append({
                    **attack,
                    "side": side,
                    "player": member["name"]
                })

    attacks.sort(key=lambda a: a["order"])

    if [a["order"] for a in attacks] != list(
        range(1, len(attacks) + 1)
    ):
        raise ValueError("Incomplete attack history.")

    scores = {"ours": 0, "theirs": 0}
    best = {"ours": {}, "theirs": {}}
    previous_leader = None

    for attack in attacks:

        side = attack["side"]
        target = attack["defenderTag"]
        stars = attack["stars"]

        previous = best[side].get(target, 0)

        attack["new_stars"] = max(
            0, stars - previous
        )

        best[side][target] = max(
            previous, stars
        )

        scores[side] += attack["new_stars"]

        attack["defender"] = names.get(
            target, "Opponent"
        )

        attack["score_after"] = (
            scores["ours"], scores["theirs"]
        )

        margin = scores["ours"] - scores["theirs"]

        leader = (
            "ours" if margin > 0 else
            "theirs" if margin < 0 else None
        )

        attack["lead_change"] = bool(
            leader
            and previous_leader
            and leader != previous_leader
        )

        if leader:
            previous_leader = leader

    if (
        scores["ours"] != own.get("stars", 0)
        or scores["theirs"] != enemy.get("stars", 0)
    ):
        raise ValueError("Score verification failed.")

    allowance = war.get(
        "attacksPerMember",
        1 if kind.upper() == "CWL" else 2
    )

    remaining = []

    for member in own.get("members", []):

        unused = max(
            0,
            allowance - len(
                member.get("attacks", [])
            )
        )

        if unused:
            remaining.append(
                (member["name"], unused)
            )

    ours = [
        a for a in attacks if a["side"] == "ours"
    ]

    theirs = [
        a for a in attacks if a["side"] == "theirs"
    ]

    return {
        "own": own,
        "enemy": enemy,
        "attacks": attacks,
        "ours": ours,
        "theirs": theirs,
        "remaining": remaining,
        "unused": sum(n for _, n in remaining),
        "max_order": max(
            (a["order"] for a in attacks),
            default=0
        )
    }


def build_embed(war, kind, report, event, cursor):

    own = report["own"]
    enemy = report["enemy"]

    recent = [
        a for a in report["attacks"]
        if a["order"] > cursor
    ]

    titles = {
        "start": "Live battlefield coverage begins!",
        "update": "Latest battlefield action",
        "lead-change": "The star lead has changed!",
        "six-hour": "Six hours remaining!",
        "one-hour": "Final call for attacks!",
        "end": "Final battlefield report"
    }

    title = titles.get(
        event, "Live Battlefield Update"
    )

    if event == "end":

        a = (
            own["stars"],
            own.get("destructionPercentage", 0)
        )

        b = (
            enemy["stars"],
            enemy.get("destructionPercentage", 0)
        )

        title = (
            "VICTORY FOR BASH NATION!" if a > b
            else "Battle complete" if a < b
            else "Battle ends in a draw"
        )

    embed = discord.Embed(
        title=title,
        description=(
            f"**{kind} | {safe(own['name'])} "
            f"vs {safe(enemy['name'])}**"
        ),
        color=GREEN,
        timestamp=now()
    )

    new_ours = [
        a for a in recent if a["side"] == "ours"
    ]

    new_theirs = [
        a for a in recent if a["side"] == "theirs"
    ]

    new_stars = sum(
        a["new_stars"] for a in new_ours
    )

    new_triples = sum(
        a["stars"] == 3 for a in new_ours
    )

    holds = sum(
        a["stars"] < 3 for a in new_theirs
    )

    if recent:

        embed.add_field(
            name="Latest developments",
            value=(
                f"{len(recent)} new "
                f"{plural(len(recent), 'attack')}\n"
                f"BashNation: {new_stars} new "
                f"{plural(new_stars, 'star')}\n"
                f"{new_triples} "
                f"{plural(new_triples, 'triple')}\n"
                f"{holds} defensive "
                f"{plural(holds, 'hold')}"
            ),
            inline=False
        )

    for label, selected in (
        ("Our attacks", new_ours),
        ("Our defensive highlights", new_theirs)
    ):

        lines = []

        for attack in selected[-8:]:

            stars = attack["stars"]

            symbols = (
                "★" * stars
                + "☆" * (3 - stars)
            )

            if label == "Our attacks":

                lines.append(
                    f"⚔️ **{safe(attack['player'])}** "
                    f"— {symbols}\n"
                    f"{attack['destructionPercentage']:.0f}% "
                    f"| +{attack['new_stars']} new stars"
                )

            elif stars < 3:

                lines.append(
                    f"🛡️ **{safe(attack['defender'])}** "
                    f"— held to {symbols}\n"
                    f"{attack['destructionPercentage']:.0f}%"
                )

        if lines:

            embed.add_field(
                name=label,
                value="\n\n".join(lines)[:1024],
                inline=False
            )

    changes = [
        a for a in recent
        if a["lead_change"]
    ]

    if changes:

        lines = []

        for attack in changes[-5:]:

            a, b = attack["score_after"]

            lines.append(
                f"Attack #{attack['order']}: "
                f"{safe(own['name'])} {a}–{b} "
                f"{safe(enemy['name'])}"
            )

        embed.add_field(
            name="Momentum shifts",
            value="\n".join(lines)[:1024],
            inline=False
        )

    embed.add_field(
        name=own["name"],
        value=f"{own['stars']} ★",
        inline=True
    )

    embed.add_field(
        name=enemy["name"],
        value=f"{enemy['stars']} ★",
        inline=True
    )

    used = len(report["ours"])
    unused = report["unused"]

    embed.add_field(
        name="Our attacks used",
        value=f"{used}/{used + unused}",
        inline=True
    )

    if event != "end":

        seconds = max(
            0,
            (
                commentary.parse_time(war["endTime"])
                - now()
            ).total_seconds()
        )

        hours, minutes = divmod(
            int(seconds / 60), 60
        )

        embed.add_field(
            name="Time remaining",
            value=f"{hours}h {minutes}m",
            inline=True
        )

    if event in ("six-hour", "one-hour", "end"):

        lines = [
            f"{safe(name)} — {count}"
            for name, count in report["remaining"]
        ]

        chunks = []
        chunk = ""

        for line in lines:

            if len(chunk) + len(line) > 950:
                chunks.append(chunk)
                chunk = ""

            chunk += line + "\n"

        if chunk:
            chunks.append(chunk)

        for chunk in chunks:

            embed.add_field(
                name=(
                    "Unused attacks" if event == "end"
                    else "Still to attack"
                ),
                value=chunk,
                inline=False
            )

    embed.set_footer(
        text="BNSN | Live Battlefield Coverage"
    )

    import contextual_reporting

    return contextual_reporting.build(
        embed, war, kind, report["own"]["tag"],
        event, cursor, detailed=False
    )


async def publish(bot, clan_tag):

    initialize()

    with connect() as db:

        channels = db.execute("""
            SELECT guild_id, channel_id
            FROM live_channels
        """).fetchall()

        wars = db.execute("""
            SELECT war_id, raw_json,
                   war_type, updated_at
            FROM wars
            WHERE state IN ('inWar', 'warEnded')
        """).fetchall()

    if not channels:
        return

    for war_id, raw, kind, updated in wars:

        try:

            war = json.loads(raw)

            age = (
                now() - datetime.fromisoformat(updated)
            ).total_seconds()

            if age > 900:
                continue

            hours = (
                commentary.parse_time(war["endTime"])
                - now()
            ).total_seconds() / 3600

            if war["state"] == "warEnded":

                if not -2 <= hours <= 0:
                    continue

            elif hours <= 0:
                continue

            report = analyze(
                war, kind, clan_tag
            )

        except Exception as exc:

            log.warning(
                "Live feed skipped %s: %s",
                war_id, exc
            )

            continue

        for guild_id, channel_id in channels:

            try:

                with connect() as db:

                    progress = db.execute("""
                        SELECT last_order, last_post
                        FROM live_progress
                        WHERE guild_id=? AND war_id=?
                    """, (
                        guild_id, war_id
                    )).fetchone()

                    sent = {
                        row[0] for row in db.execute("""
                            SELECT event FROM live_events
                            WHERE guild_id=? AND war_id=?
                        """, (guild_id, war_id))
                    }

                cursor, last_post = (
                    progress or (0, None)
                )

                recent = [
                    a for a in report["attacks"]
                    if a["order"] > cursor
                ]

                elapsed = (
                    (
                        now() - datetime.fromisoformat(
                            last_post
                        )
                    ).total_seconds()
                    if last_post else MIN_INTERVAL
                )

                priority_alerts = []

                if war["state"] == "inWar" and progress:
                    allowance = war.get(
                        "attacksPerMember",
                        1 if kind.upper() == "CWL" else 2
                    )

                    priority_alerts = exceptional_events.detect(
                        report, cursor, allowance
                    )

                event = None

                if war["state"] == "warEnded":

                    if "end" not in sent:
                        event = "end"

                elif hours <= 1 and (
                    report["unused"]
                    and "one-hour" not in sent
                ):
                    event = "one-hour"

                elif 1 < hours <= 6 and (
                    "six-hour" not in sent
                ):
                    event = "six-hour"

                elif not progress and not sent:
                    event = "start"

                elif any(
                    a["lead_change"] for a in recent
                ):
                    event = "lead-change"

                elif priority_alerts:
                    event = "update"

                elif (
                    len(recent) >= ATTACK_THRESHOLD
                    and elapsed >= MIN_INTERVAL
                ):
                    event = "update"

                if event is None:
                    continue

                event_key = (
                    f"{event}-{report['max_order']}"
                    if event in (
                        "update", "lead-change"
                    )
                    else event
                )

                if event_key in sent:
                    continue

                channel = bot.get_channel(
                    int(channel_id)
                )

                if channel is None:
                    channel = await bot.fetch_channel(
                        int(channel_id)
                    )

                if not isinstance(
                    channel, discord.TextChannel
                ):
                    continue

                if str(channel.guild.id) != guild_id:
                    continue

                embed = build_embed(
                    war, kind, report, event, cursor
                )

                if priority_alerts and event in (
                    "update", "lead-change"
                ):
                    lines = []

                    priority = {
                        "Victory clinched": 0,
                        "Exceptional Giant Slayer": 1,
                        "Comeback": 2,
                        "Exceptional defensive hold": 3,
                        "Offensive momentum": 4,
                        "Triple streak": 5,
                        "Lead change": 6
                    }

                    ordered = sorted(
                        priority_alerts,
                        key=lambda a: (
                            priority.get(a["category"], 9),
                            -a["order"]
                        )
                    )

                    for alert in ordered[:5]:
                        message = safe(alert["message"])

                        line = (
                            f"**{alert['category']}** | "
                            f"{message}"
                        )

                        candidate = "\\n".join(
                            lines + [line]
                        )

                        if (
                            len(candidate) <= 1000
                            and len(embed) + len(candidate)
                            + 40 <= 5900
                        ):
                            lines.append(line)

                    if lines and len(embed.fields) < 25:

                        embed.add_field(
                            name="⚡ Exceptional battlefield events",
                            value="\\n".join(lines),
                            inline=False
                        )

                        if any(
                            a["category"] == "Victory clinched"
                            for a in priority_alerts
                        ):
                            embed.title = "🔒 VICTORY CLINCHED!"

                        else:
                            embed.title = (
                                "⚡ EXCEPTIONAL BATTLEFIELD UPDATE"
                            )

                await channel.send(
                    embed=embed,
                    allowed_mentions=(
                        discord.AllowedMentions.none()
                    )
                )

                timestamp = now().isoformat()

                with connect() as db:

                    db.execute("""
                        INSERT OR IGNORE INTO live_events
                        VALUES (?, ?, ?, ?)
                    """, (
                        guild_id, war_id,
                        event_key, timestamp
                    ))

                    db.execute("""
                        INSERT OR REPLACE INTO live_progress
                        VALUES (?, ?, ?, ?)
                    """, (
                        guild_id, war_id,
                        report["max_order"],
                        timestamp
                    ))

                log.info(
                    "Live feed published %s for %s",
                    event_key, war_id
                )

            except Exception:

                log.exception(
                    "Live feed delivery failed for %s",
                    war_id
                )


def register(bot, war_group, clan_tag):

    initialize()

    @tasks.loop(minutes=5)
    async def live_tracker():

        try:
            await publish(bot, clan_tag)
        except Exception:
            log.exception("Live tracker failed")

    async def start_live_tracker():

        if not live_tracker.is_running():
            live_tracker.start()

    bot.add_listener(
        start_live_tracker, "on_ready"
    )

    @war_group.command(
        name="live-configure",
        description="Configure live battlefield coverage"
    )
    @app_commands.checks.has_permissions(
        manage_guild=True
    )
    async def configure(
        interaction: discord.Interaction,
        channel: discord.TextChannel
    ):

        if (
            not interaction.guild
            or channel.guild.id != interaction.guild.id
        ):

            await interaction.response.send_message(
                "Select a channel in this server.",
                ephemeral=True
            )
            return

        me = interaction.guild.me

        if me is None:

            await interaction.response.send_message(
                "Unable to verify bot permissions.",
                ephemeral=True
            )
            return

        permissions = channel.permissions_for(me)

        if not (
            permissions.view_channel
            and permissions.send_messages
            and permissions.embed_links
        ):

            await interaction.response.send_message(
                "The bot needs View Channel, Send "
                "Messages and Embed Links permissions.",
                ephemeral=True
            )
            return

        with connect() as db:

            db.execute("""
                INSERT OR REPLACE INTO live_channels
                VALUES (?, ?)
            """, (
                str(interaction.guild_id),
                str(channel.id)
            ))

        await interaction.response.send_message(
            f"Live coverage configured for "
            f"{channel.mention}.\n"
            "Updates require two new attacks, "
            "with priority coverage of star lead changes.",
            ephemeral=True
        )

    @war_group.command(
        name="live-disable",
        description="Disable live battlefield coverage"
    )
    @app_commands.checks.has_permissions(
        manage_guild=True
    )
    async def disable(
        interaction: discord.Interaction
    ):

        with connect() as db:

            db.execute("""
                DELETE FROM live_channels
                WHERE guild_id=?
            """, (str(interaction.guild_id),))

        await interaction.response.send_message(
            "Live battlefield coverage disabled. "
            "Other commentary channels are unaffected.",
            ephemeral=True
        )

    @war_group.command(
        name="live-status",
        description="Check live battlefield coverage"
    )
    async def status(
        interaction: discord.Interaction
    ):

        with connect() as db:

            channel = db.execute("""
                SELECT channel_id FROM live_channels
                WHERE guild_id=?
            """, (
                str(interaction.guild_id),
            )).fetchone()

            count = db.execute("""
                SELECT COUNT(*) FROM live_events
                WHERE guild_id=?
            """, (
                str(interaction.guild_id),
            )).fetchone()[0]

        embed = discord.Embed(
            title="BNSN | Live Feed Status",
            color=GREEN
        )

        embed.add_field(
            name="Configured channel",
            value=(
                f"<#{channel[0]}>"
                if channel else "Not configured"
            ),
            inline=False
        )

        embed.add_field(
            name="Monitoring",
            value=(
                "Running"
                if live_tracker.is_running()
                else "Stopped"
            )
        )

        embed.add_field(
            name="Attack threshold",
            value=str(ATTACK_THRESHOLD)
        )

        embed.add_field(
            name="Announcements recorded",
            value=str(count)
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )
