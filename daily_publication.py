"""Scheduled BNSN Daily Discord editions."""

import json
import logging
import sqlite3

from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import discord
from discord.ext import tasks
from discord import app_commands

import daily_newsroom

BASE = Path(__file__).resolve().parent
DB = BASE / "data/clan.db"
EASTERN = ZoneInfo("America/New_York")

log = logging.getLogger("daily_publication")


def now():
    return datetime.now(timezone.utc)


def connect():
    return sqlite3.connect(DB, timeout=30)


def initialize():

    with connect() as db:

        db.executescript("""
            CREATE TABLE IF NOT EXISTS daily_news_channels (
                guild_id TEXT PRIMARY KEY,
                channel_id TEXT NOT NULL,
                enabled_at TEXT NOT NULL,
                hour INTEGER NOT NULL DEFAULT 8
            );

            CREATE TABLE IF NOT EXISTS daily_news_editions (
                guild_id TEXT NOT NULL,
                edition_date TEXT NOT NULL,
                channel_id TEXT NOT NULL,
                period_start TEXT NOT NULL,
                period_end TEXT NOT NULL,
                status TEXT NOT NULL,
                message_id TEXT,
                embed_json TEXT NOT NULL,
                PRIMARY KEY (guild_id, edition_date)
            );
        """)


def period_start(guild, end):

    with connect() as db:

        row = db.execute("""
            SELECT MAX(period_end)
            FROM daily_news_editions
            WHERE guild_id=?
              AND status='sent'
        """, (guild,)).fetchone()

    if row and row[0]:

        cutoff = datetime.fromisoformat(row[0])

        if cutoff < end:
            return cutoff

    return end - timedelta(hours=24)


async def publish(bot, guild, channel_id):

    end = now()
    date = end.astimezone(EASTERN).date().isoformat()

    channel = bot.get_channel(int(channel_id))

    if not isinstance(channel, discord.TextChannel):
        return "Configured channel unavailable."

    if str(channel.guild.id) != guild:
        return "Channel verification failed."

    with connect() as db:

        existing = db.execute("""
            SELECT status
            FROM daily_news_editions
            WHERE guild_id=? AND edition_date=?
        """, (guild, date)).fetchone()

    if existing:
        return f"Today's edition status: {existing[0]}."

    start = period_start(guild, end)

    embed = daily_newsroom.build(start, end)

    if (
        len(embed) > 6000
        or len(embed.fields) > 25
        or any(
            len(f.value) > 1024
            or len(f.name) > 256
            for f in embed.fields
        )
    ):
        raise ValueError("Edition exceeds Discord limits.")

    payload = json.dumps(
        embed.to_dict(),
        ensure_ascii=False
    )

    # Reserve before sending to prevent duplicate
    # editions during overlapping publication attempts.

    with connect() as db:

        result = db.execute("""
            INSERT OR IGNORE INTO daily_news_editions
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            guild, date, channel_id,
            start.isoformat(),
            end.isoformat(),
            "sending", None, payload
        ))

        if result.rowcount != 1:
            return "Today's edition is already reserved."

    try:

        message = await channel.send(
            embed=embed,
            allowed_mentions=discord.AllowedMentions.none()
        )

    except Exception:

        with connect() as db:

            db.execute("""
                UPDATE daily_news_editions
                SET status='uncertain'
                WHERE guild_id=? AND edition_date=?
            """, (guild, date))

        log.exception("Daily edition delivery failed")
        return "Delivery uncertain. Automatic retry blocked."

    with connect() as db:

        db.execute("""
            UPDATE daily_news_editions
            SET status='sent', message_id=?
            WHERE guild_id=? AND edition_date=?
        """, (
            str(message.id), guild, date
        ))

    log.info(
        "BNSN Daily edition published: %s",
        date
    )

    return "Today's BNSN Daily edition published."


def register(bot, group):

    initialize()

    @tasks.loop(minutes=5)
    async def tracker():

        try:

            local = now().astimezone(EASTERN)

            with connect() as db:

                channels = db.execute("""
                    SELECT guild_id, channel_id,
                           enabled_at, hour
                    FROM daily_news_channels
                """).fetchall()

            for guild, channel, enabled, hour in channels:

                scheduled = local.replace(
                    hour=hour,
                    minute=0,
                    second=0,
                    microsecond=0
                )

                if local < scheduled:
                    continue

                if datetime.fromisoformat(enabled) > scheduled:
                    continue

                try:
                    await publish(bot, guild, channel)

                except Exception:
                    log.exception(
                        "Daily edition failed for guild %s",
                        guild
                    )

        except Exception:
            log.exception("Daily newsroom tracker failed")

    async def start_tracker():

        if not tracker.is_running():
            tracker.start()

    bot.add_listener(start_tracker, "on_ready")

    @group.command(
        name="daily-configure",
        description="Configure automatic BNSN Daily editions"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def configure(
        interaction: discord.Interaction,
        channel: discord.TextChannel
    ):

        if (
            not interaction.guild
            or channel.guild.id != interaction.guild.id
            or not interaction.guild.me
        ):
            await interaction.response.send_message(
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
            await interaction.response.send_message(
                "Bot needs View Channel, Send Messages "
                "and Embed Links permissions.",
                ephemeral=True
            )
            return

        with connect() as db:

            db.execute("""
                INSERT OR REPLACE INTO daily_news_channels
                VALUES (?, ?, ?, 8)
            """, (
                str(interaction.guild_id),
                str(channel.id),
                now().isoformat()
            ))

        await interaction.response.send_message(
            f"BNSN Daily configured for {channel.mention}.\n"
            "Morning edition: 8 AM Eastern.",
            ephemeral=True
        )

    @group.command(
        name="daily-preview",
        description="Privately preview the next daily edition"
    )
    async def preview(interaction: discord.Interaction):

        await interaction.response.defer(ephemeral=True)

        end = now()

        embed = daily_newsroom.build(
            period_start(str(interaction.guild_id), end),
            end
        )

        await interaction.followup.send(
            embed=embed,
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none()
        )

    @group.command(
        name="daily-publish",
        description="Publish today's BNSN Daily edition"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def manual(interaction: discord.Interaction):

        await interaction.response.defer(ephemeral=True)

        guild = str(interaction.guild_id)

        with connect() as db:

            row = db.execute("""
                SELECT channel_id
                FROM daily_news_channels
                WHERE guild_id=?
            """, (guild,)).fetchone()

        result = (
            await publish(bot, guild, row[0])
            if row else "Configure the daily channel first."
        )

        await interaction.followup.send(
            result, ephemeral=True
        )

    @group.command(
        name="daily-status",
        description="Check daily newsroom settings"
    )
    async def status(interaction: discord.Interaction):

        guild = str(interaction.guild_id)

        with connect() as db:

            channel = db.execute("""
                SELECT channel_id, hour
                FROM daily_news_channels
                WHERE guild_id=?
            """, (guild,)).fetchone()

            latest = db.execute("""
                SELECT edition_date, status
                FROM daily_news_editions
                WHERE guild_id=?
                ORDER BY edition_date DESC
                LIMIT 1
            """, (guild,)).fetchone()

        configured = (
            f"<#{channel[0]}>"
            if channel else "Not configured"
        )

        schedule = (
            f"{channel[1]:02d}:00 Eastern"
            if channel else "Disabled"
        )

        last = (
            f"{latest[0]} — {latest[1]}"
            if latest else "None"
        )

        await interaction.response.send_message(
            f"**BNSN Daily Newsroom**\n"
            f"Channel: {configured}\n"
            f"Schedule: {schedule}\n"
            f"Last edition: {last}\n"
            f"Monitoring: "
            f"{'Running' if tracker.is_running() else 'Stopped'}",
            ephemeral=True
        )

    @group.command(
        name="daily-disable",
        description="Disable automatic daily editions"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def disable(interaction: discord.Interaction):

        with connect() as db:

            db.execute("""
                DELETE FROM daily_news_channels
                WHERE guild_id=?
            """, (str(interaction.guild_id),))

        await interaction.response.send_message(
            "Automatic daily publication disabled. "
            "Edition history preserved.",
            ephemeral=True
        )
