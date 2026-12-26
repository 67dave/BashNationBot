"""Automatic BNSN achievement announcements."""

import asyncio
import logging

from contextlib import closing

import discord
from discord import app_commands
from discord.ext import tasks

import achievement_tracker as tracker
import bot_store
import live_feed

log = logging.getLogger("achievement_publication")

GREEN = 0x39FF14

ICONS = {
    "Giant Slayer": "⚔️",
    "Speed Demon": "⚡",
    "Triple Threat": "🔥",
    "Defensive Stand": "🛡️",
    "Rising Power": "🏰",
    "Maxed Out": "💪",
    "History Maker": "📚",
    "Personal Best": "🏆",
    "Clan Contributor": "🤝",
    "Rising Star": "🌟"
}


def connect():
    return bot_store.connect(core=True)


def initialize():

    tracker.initialize()

    with closing(connect()) as db, db:

        db.executescript("""
            CREATE TABLE IF NOT EXISTS achievement_channels (
                guild_id TEXT PRIMARY KEY,
                channel_id TEXT NOT NULL,
                enabled_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS achievement_delivery (
                guild_id TEXT NOT NULL,
                achievement_id TEXT NOT NULL,
                status TEXT NOT NULL,
                message_id TEXT,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (
                    guild_id, achievement_id
                )
            );
        """)


def safe(value):
    return live_feed.safe(value)


def pending(guild, enabled, limit=8):

    with closing(connect()) as db:

        db.row_factory = __import__("sqlite3").Row

        rows = db.execute("""
            SELECT a.*
            FROM core.achievement_registry a
            LEFT JOIN achievement_delivery d
              ON d.achievement_id=a.achievement_id
              AND d.guild_id=?
            WHERE a.detected_at >= ?
              AND a.registered_at >= ?
              AND a.category != 'Power Watch'
              AND d.achievement_id IS NULL
            ORDER BY a.detected_at, a.achievement_id
            LIMIT ?
        """, (
            guild, enabled, enabled, limit
        )).fetchall()

    return [dict(row) for row in rows]


def build(events):

    embed = discord.Embed(
        title="🏆 BNSN | Achievement Spotlight",
        description=(
            "**Celebrating excellence across "
            "the BashNation family.**"
        ),
        color=GREEN
    )

    for event in events[:8]:

        category = event["category"]
        icon = ICONS.get(category, "🌟")

        clan = tracker.CLANS.get(
            event["clan_tag"],
            event["clan_tag"]
        )

        if event["clan_tag"] == "#FAMILYCLAN_2":
            clan += " — Main family clan"

        embed.add_field(
            name=f"{icon} {safe(category)}"[:256],
            value=(
                f"**{safe(event['headline'])[:250]}**\n"
                f"{safe(event['detail'])[:300]}\n"
                f"Clan: {safe(clan)}"
            )[:1000],
            inline=False
        )

    if not events:
        embed.description = (
            "No new achievements awaiting publication."
        )

    embed.set_footer(
        text="BNSN | Every contribution matters."
    )

    assert len(embed) <= 6000

    return embed


async def publish(bot, guild, channel_id, enabled):

    channel = bot.get_channel(int(channel_id))

    if not isinstance(channel, discord.TextChannel):
        return 0

    if str(channel.guild.id) != guild:
        return 0

    events = pending(guild, enabled)

    if not events:
        return 0

    reserved = []

    with closing(connect()) as db, db:

        configuration = db.execute("""
            SELECT channel_id, enabled_at
            FROM achievement_channels
            WHERE guild_id=?
        """, (guild,)).fetchone()

        if configuration != (channel_id, enabled):
            return 0

        for event in events:

            result = db.execute("""
                INSERT OR IGNORE
                INTO achievement_delivery
                VALUES (?, ?, 'sending', NULL, ?)
            """, (
                guild,
                event["achievement_id"],
                tracker.now()
            ))

            if result.rowcount == 1:
                reserved.append(event)

    if not reserved:
        return 0

    try:

        message = await channel.send(
            embed=build(reserved),
            allowed_mentions=discord.AllowedMentions.none()
        )

    except Exception:

        with closing(connect()) as db, db:

            for event in reserved:

                db.execute("""
                    UPDATE achievement_delivery
                    SET status='uncertain', updated_at=?
                    WHERE guild_id=? AND achievement_id=?
                """, (
                    tracker.now(),
                    guild,
                    event["achievement_id"]
                ))

        log.exception("Achievement delivery uncertain")
        return 0

    with closing(connect()) as db, db:

        for event in reserved:

            db.execute("""
                UPDATE achievement_delivery
                SET status='sent',
                    message_id=?,
                    updated_at=?
                WHERE guild_id=? AND achievement_id=?
            """, (
                str(message.id),
                tracker.now(),
                guild,
                event["achievement_id"]
            ))

    log.info(
        "Published %s achievements",
        len(reserved)
    )

    return len(reserved)


def register(bot):

    initialize()

    group = app_commands.Group(
        name="achievements",
        description="BNSN player achievement center"
    )

    @tasks.loop(minutes=5)
    async def monitor():

        try:

            await asyncio.to_thread(tracker.collect)

            with closing(connect()) as db:

                channels = db.execute("""
                    SELECT guild_id, channel_id, enabled_at
                    FROM achievement_channels
                """).fetchall()

            for guild, channel, enabled in channels:

                try:
                    await publish(
                        bot, guild, channel, enabled
                    )

                except Exception:
                    log.exception(
                        "Achievement publication failed"
                    )

        except Exception:
            log.exception("Achievement monitoring failed")

    async def start_monitor():

        if not monitor.is_running():
            monitor.start()

    bot.add_listener(start_monitor, "on_ready")

    @group.command(
        description="Configure achievement announcements"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def configure(
        interaction: discord.Interaction,
        channel: discord.TextChannel
    ):

        await interaction.response.defer(ephemeral=True)

        if (
            not interaction.guild
            or channel.guild.id != interaction.guild.id
            or not interaction.guild.me
        ):
            await interaction.followup.send(
                "Select a channel in this server.",
                ephemeral=True
            )
            return

        permissions = channel.permissions_for(
            interaction.guild.me
        )

        if not (
            permissions.view_channel
            and permissions.send_messages
            and permissions.embed_links
        ):
            await interaction.followup.send(
                "Bot requires View Channel, "
                "Send Messages and Embed Links.",
                ephemeral=True
            )
            return

        # Register existing achievements before enabling
        # announcements to prevent historical flooding.

        await asyncio.to_thread(tracker.collect)

        with closing(connect()) as db, db:

            db.execute("""
                INSERT OR REPLACE
                INTO achievement_channels
                VALUES (?, ?, ?)
            """, (
                str(interaction.guild_id),
                str(channel.id),
                tracker.now()
            ))

        await interaction.followup.send(
            f"Achievement announcements enabled "
            f"in {channel.mention}.\n"
            "Historical backlog suppressed.",
            ephemeral=True
        )

    @group.command(
        description="View recent registered achievements"
    )
    async def latest(
        interaction: discord.Interaction
    ):

        with closing(connect()) as db:

            db.row_factory = __import__("sqlite3").Row

            rows = db.execute("""
                SELECT *
                FROM core.achievement_registry
                WHERE category != 'Power Watch'
                ORDER BY detected_at DESC
                LIMIT 8
            """).fetchall()

        await interaction.response.send_message(
            embed=build([dict(row) for row in rows]),
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none()
        )

    @group.command(
        description="Preview pending achievement announcements"
    )
    async def preview(
        interaction: discord.Interaction
    ):

        guild = str(interaction.guild_id)

        with closing(connect()) as db:

            row = db.execute("""
                SELECT enabled_at
                FROM achievement_channels
                WHERE guild_id=?
            """, (guild,)).fetchone()

        events = pending(
            guild, row[0]
        ) if row else []

        await interaction.response.send_message(
            embed=build(events),
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none()
        )

    @group.command(
        description="Check achievement monitoring status"
    )
    async def status(
        interaction: discord.Interaction
    ):

        guild = str(interaction.guild_id)

        with closing(connect()) as db:

            channel = db.execute("""
                SELECT channel_id, enabled_at
                FROM achievement_channels
                WHERE guild_id=?
            """, (guild,)).fetchone()

            counts = db.execute("""
                SELECT status, COUNT(*)
                FROM achievement_delivery
                WHERE guild_id=?
                GROUP BY status
            """, (guild,)).fetchall()

        total = sum(
            count for _, count in tracker.summary()
        )

        delivery = "\n".join(
            f"{state}: {count}"
            for state, count in counts
        ) or "No deliveries yet."

        destination = (
            f"<#{channel[0]}>"
            if channel else "Not configured"
        )

        await interaction.response.send_message(
            "**BNSN Achievement Center**\n"
            f"Channel: {destination}\n"
            f"Registered achievements: {total}\n"
            f"Monitoring: "
            f"{'Running' if monitor.is_running() else 'Stopped'}"
            f"\n\n{delivery}",
            ephemeral=True
        )

    @group.command(
        description="Disable achievement announcements"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def disable(
        interaction: discord.Interaction
    ):

        with closing(connect()) as db, db:

            db.execute("""
                DELETE FROM achievement_channels
                WHERE guild_id=?
            """, (str(interaction.guild_id),))

        await interaction.response.send_message(
            "Automatic announcements disabled. "
            "Achievement history preserved.",
            ephemeral=True
        )

    bot.tree.add_command(group)
