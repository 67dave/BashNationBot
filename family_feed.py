"""BNSN Around the Family battlefield coverage."""

import json
import sqlite3

from pathlib import Path

import discord
import bot_store
import live_feed
import exceptional_events
import battlefield_intelligence

BASE = Path(__file__).resolve().parent
DB = BASE / "data/clan.db"
CONFIG = BASE / "family_clans.json"


def registry():

    return {
        item["tag"]: item["role"]
        for item in json.loads(CONFIG.read_text())
        if item["role"] != "home"
    }


def load_wars():

    clans = registry()
    results = []

    with sqlite3.connect(
        f"file:{DB}?mode=ro",
        uri=True,
        timeout=10
    ) as db:

        db.row_factory = sqlite3.Row

        rows = db.execute("""
            SELECT war_tag, season, round_number,
                   state, start_time, end_time,
                   observed_at, raw_json
            FROM family_wars
            ORDER BY end_time DESC
        """).fetchall()

    for row in rows:

        war = json.loads(row["raw_json"])

        for team in ("clan", "opponent"):

            clan = war.get(team, {})
            tag = clan.get("tag")

            if tag not in clans:
                continue

            results.append({
                "war_tag": row["war_tag"],
                "clan_tag": tag,
                "clan_name": clan["name"],
                "role": clans[tag],
                "season": row["season"],
                "round": row["round_number"],
                "state": row["state"],
                "start": row["start_time"],
                "end": row["end_time"],
                "observed": row["observed_at"],
                "war": war
            })

    return results


def build(item, cursor=0):

    war = item["war"]

    report = live_feed.analyze(
        war, "CWL", item["clan_tag"]
    )

    for key in ("ours", "theirs"):

        team = (
            report["own"]
            if key == "ours"
            else report["enemy"]
        )

        if len(report[key]) != team["attacks"]:
            raise ValueError(
                "Incomplete attack coverage"
            )

    event = (
        "end" if item["state"] == "warEnded"
        else "update"
    )

    embed = live_feed.build_embed(
        war, "CWL", report, event, cursor
    )

    title = (
        "BNSN | Around the Family"
    )

    if item["role"] == "family_main":
        title += " | Main Family Clan"

    embed.set_author(name=title)

    footer = (
        f"{item['clan_name']} | "
        f"CWL Round {item['round']} | "
        f"{'FINAL' if event == 'end' else 'LIVE'}"
    )

    embed.set_footer(text=footer)

    if len(embed) > 6000:
        raise ValueError("Embed too large")

    return embed, report


# Automated family notification delivery.

import logging

from datetime import datetime, timezone
from discord.ext import tasks
from discord import app_commands

log = logging.getLogger("family_feed")


def connect():
    return bot_store.connect()


def initialize():

    with connect() as db:

        db.executescript("""
            CREATE TABLE IF NOT EXISTS family_feed_channels (
                guild_id TEXT PRIMARY KEY,
                channel_id TEXT NOT NULL,
                enabled_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS family_feed_progress (
                guild_id TEXT NOT NULL,
                clan_tag TEXT NOT NULL,
                war_tag TEXT NOT NULL,
                last_order INTEGER NOT NULL,
                last_state TEXT NOT NULL,
                last_post TEXT NOT NULL,
                PRIMARY KEY (
                    guild_id, clan_tag, war_tag
                )
            );
        """)


def now():
    return datetime.now(timezone.utc)


def corrected_embed(item, cursor):

    embed, report = build(item, cursor)

    if embed.description:
        embed.description = embed.description.replace(
            "BashNation:",
            item["clan_name"] + ":"
        )

    for index, field in enumerate(embed.fields):

        embed.set_field_at(
            index,
            name=field.name,
            value=field.value.replace(
                "BashNation:",
                item["clan_name"] + ":"
            ),
            inline=field.inline
        )

    return embed, report


def save_progress(guild, item, order):

    with connect() as db:

        db.execute("""
            INSERT OR REPLACE INTO family_feed_progress
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            guild,
            item["clan_tag"],
            item["war_tag"],
            order,
            item["state"],
            now().isoformat()
        ))


async def publish(bot):

    with connect() as db:

        channels = db.execute("""
            SELECT guild_id, channel_id, enabled_at
            FROM family_feed_channels
        """).fetchall()

    if not channels:
        return

    wars = load_wars()

    for guild, channel_id, enabled_at in channels:

        channel = bot.get_channel(int(channel_id))

        if not isinstance(channel, discord.TextChannel):
            continue

        if str(channel.guild.id) != guild:
            continue

        for item in wars:

            try:

                state = item["state"]

                if state not in ("inWar", "warEnded"):
                    continue

                observed = datetime.fromisoformat(
                    item["observed"]
                )

                age = (
                    now() - observed
                ).total_seconds()

                if not 0 <= age <= 900:
                    continue

                end = live_feed.commentary.parse_time(
                    item["end"]
                )

                start = live_feed.commentary.parse_time(
                    item["start"]
                )

                if state == "inWar" and end <= now():
                    continue

                if state == "warEnded":
                    if end < datetime.fromisoformat(enabled_at):
                        continue
                    if not 0 <= (now()-end).total_seconds() <= 7200:
                        continue

                with connect() as db:

                    progress = db.execute("""
                        SELECT last_order, last_state,
                               last_post
                        FROM family_feed_progress
                        WHERE guild_id=?
                          AND clan_tag=?
                          AND war_tag=?
                    """, (
                        guild,
                        item["clan_tag"],
                        item["war_tag"]
                    )).fetchone()

                cursor = progress[0] if progress else 0

                embed, report = corrected_embed(
                    item, cursor
                )

                maximum = report["max_order"]

                if not progress:

                    # Do not replay existing live activity
                    # when coverage is first enabled.

                    if (
                        state == "inWar"
                        and start < datetime.fromisoformat(
                            enabled_at
                        )
                    ):
                        save_progress(
                            guild, item, maximum
                        )
                        continue

                if progress:

                    if progress[1] == "warEnded":
                        continue

                    if maximum < cursor:
                        continue

                if state == "inWar" and progress:

                    elapsed = (
                        now() - datetime.fromisoformat(
                            progress[2]
                        )
                    ).total_seconds()

                    priority = exceptional_events.detect(
                        report, cursor, 1
                    )

                    if not priority and not (
                        maximum - cursor >= 4
                        and elapsed >= 1800
                    ):
                        continue

                    if priority:

                        lines = []

                        for alert in priority[:5]:

                            line = live_feed.safe(
                                alert["message"]
                            )

                            candidate = "\n".join(
                                lines + [line]
                            )

                            if len(candidate) <= 950:
                                lines.append(line)

                        if (
                            lines
                            and len(embed.fields) < 25
                            and len(embed)
                            + len("\n".join(lines))
                            + 40 <= 5900
                        ):
                            embed.add_field(
                                name="⚡ Exceptional events",
                                value="\n".join(lines),
                                inline=False
                            )

                if state == "inWar" and not progress:
                    embed.title = "⚔️ Family battlefield coverage"

                if len(embed) > 6000:
                    continue

                await channel.send(
                    embed=embed,
                    allowed_mentions=(
                        discord.AllowedMentions.none()
                    )
                )

                save_progress(
                    guild, item, maximum
                )

                log.info(
                    "Family feed published %s round %s %s",
                    item["clan_name"],
                    item["round"],
                    state
                )

            except Exception:
                log.exception(
                    "Family feed failed for %s",
                    item["clan_name"]
                )


def register(bot, war_group):

    initialize()

    @tasks.loop(minutes=5)
    async def tracker():

        try:
            await publish(bot)

        except Exception:
            log.exception("Family tracker failed")

    async def start_tracker():

        if not tracker.is_running():
            tracker.start()

    bot.add_listener(start_tracker, "on_ready")

    @war_group.command(
        name="family-configure",
        description="Configure Around the Family coverage"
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
                "The bot needs View Channel, Send Messages "
                "and Embed Links permissions.",
                ephemeral=True
            )
            return

        with connect() as db:

            db.execute("""
                INSERT OR REPLACE INTO family_feed_channels
                VALUES (?, ?, ?)
            """, (
                str(interaction.guild_id),
                str(channel.id),
                now().isoformat()
            ))

        await interaction.response.send_message(
            f"Around the Family configured for "
            f"{channel.mention}. "
            "Historical reports will not be replayed.",
            ephemeral=True
        )

    @war_group.command(
        name="family-disable",
        description="Disable Around the Family coverage"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def disable(interaction: discord.Interaction):

        with connect() as db:

            db.execute("""
                DELETE FROM family_feed_channels
                WHERE guild_id=?
            """, (str(interaction.guild_id),))

        await interaction.response.send_message(
            "Family coverage disabled.",
            ephemeral=True
        )

    @war_group.command(
        name="family-status",
        description="Check family battlefield monitoring"
    )
    async def status(interaction: discord.Interaction):

        with connect() as db:

            channel = db.execute("""
                SELECT channel_id
                FROM family_feed_channels
                WHERE guild_id=?
            """, (str(interaction.guild_id),)).fetchone()

            count = db.execute("""
                SELECT COUNT(*)
                FROM family_feed_progress
                WHERE guild_id=?
            """, (str(interaction.guild_id),)).fetchone()[0]

        configured = (
            f"<#{channel[0]}>"
            if channel else "Not configured"
        )

        await interaction.response.send_message(
            f"**BNSN Around the Family**\n"
            f"Channel: {configured}\n"
            f"Monitoring: "
            f"{'Running' if tracker.is_running() else 'Stopped'}\n"
            f"Tracked clan wars: {count}\n"
            "Interval: 5 minutes\n"
            "Affiliate replay requests: Disabled",
            ephemeral=True
        )
