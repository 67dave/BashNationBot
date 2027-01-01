"""BashNation giveaway scheduling and announcements."""

import logging

from contextlib import closing
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import tasks

import giveaway_events as events
import giveaway_admin as admin
import giveaway_launch as launch
import giveaway_messages as messages
import giveaway_eligibility as eligibility

EASTERN = ZoneInfo("America/New_York")
log = logging.getLogger("giveaway_publication")


def now():
    return datetime.now(timezone.utc)


def initialize():

    with closing(events.connect()) as db, db:

        db.executescript("""
            CREATE TABLE IF NOT EXISTS giveaway_channels (
                guild_id TEXT PRIMARY KEY,
                channel_id TEXT NOT NULL,
                configured_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS giveaway_publications (
                event_id INTEGER NOT NULL,
                publication_key TEXT NOT NULL,
                channel_id TEXT NOT NULL,
                status TEXT NOT NULL,
                message_id TEXT,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(event_id, publication_key),
                FOREIGN KEY(event_id)
                    REFERENCES giveaway_events(id)
            );
        """)


def schedule(guild, event_id, value, actor):

    local = datetime.strptime(
        value, "%Y-%m-%d %H:%M"
    )

    first = local.replace(
        tzinfo=EASTERN, fold=0
    )

    second = local.replace(
        tzinfo=EASTERN, fold=1
    )

    if first.utcoffset() != second.utcoffset():
        raise ValueError(
            "Ambiguous or nonexistent Eastern time. "
            "Choose another drawing time."
        )

    scheduled = first.astimezone(timezone.utc)

    event = events.get(guild, event_id)

    month_end = eligibility.lock_from(
        event["month"], event["rules"]
    )

    if scheduled < month_end:
        raise ValueError(
            "Drawing must follow the eligibility month."
        )

    if scheduled <= now():
        raise ValueError(
            "Drawing time must be in the future."
        )

    with closing(events.connect()) as db, db:

        result = db.execute("""
            UPDATE giveaway_events
            SET draw_at=?
            WHERE id=? AND guild_id=?
              AND status IN ('OPEN', 'FROZEN')
        """, (
            scheduled.isoformat(),
            event_id,
            str(guild)
        ))

        if result.rowcount != 1:
            raise ValueError(
                "Event cannot be rescheduled."
            )

        events.audit(
            db, event_id,
            "DRAW SCHEDULED", actor,
            {"draw_at": scheduled.isoformat()}
        )

    return scheduled


def latest_draw(event_id):

    with closing(events.connect()) as db:

        row = db.execute("""
            SELECT *
            FROM giveaway_draws
            WHERE event_id=?
            ORDER BY draw_number DESC
            LIMIT 1
        """, (event_id,)).fetchone()

    return dict(row) if row else None


def channel_id(guild):

    with closing(events.connect()) as db:

        row = db.execute("""
            SELECT channel_id
            FROM giveaway_channels
            WHERE guild_id=?
        """, (str(guild),)).fetchone()

    return row[0] if row else None


async def publish(
    bot, guild, event_id,
    key, embed
):

    destination = channel_id(guild)

    if not destination:
        return "Configure the giveaway channel first."

    channel = bot.get_channel(int(destination))

    if not isinstance(channel, discord.TextChannel):
        return "Configured channel unavailable."

    if str(channel.guild.id) != str(guild):
        return "Channel verification failed."

    if len(embed) > 6000:
        raise ValueError("Announcement too large.")

    with closing(events.connect()) as db, db:

        result = db.execute("""
            INSERT OR IGNORE
            INTO giveaway_publications
            VALUES (?, ?, ?, 'sending', NULL, ?)
        """, (
            event_id,
            key,
            destination,
            now().isoformat()
        ))

        if result.rowcount != 1:

            row = db.execute("""
                SELECT status
                FROM giveaway_publications
                WHERE event_id=?
                  AND publication_key=?
            """, (event_id, key)).fetchone()

            return (
                "Announcement already recorded: "
                + row[0]
            )

    try:

        message = await channel.send(
            embed=embed,
            allowed_mentions=(
                discord.AllowedMentions.none()
            )
        )

    except Exception:

        with closing(events.connect()) as db, db:

            db.execute("""
                UPDATE giveaway_publications
                SET status='uncertain',
                    updated_at=?
                WHERE event_id=?
                  AND publication_key=?
            """, (
                now().isoformat(),
                event_id, key
            ))

        log.exception(
            "Giveaway announcement delivery failed"
        )

        return (
            "Delivery uncertain. "
            "Automatic retry blocked."
        )

    with closing(events.connect()) as db, db:

        db.execute("""
            UPDATE giveaway_publications
            SET status='sent',
                message_id=?,
                updated_at=?
            WHERE event_id=?
              AND publication_key=?
        """, (
            str(message.id),
            now().isoformat(),
            event_id, key
        ))

    return "Announcement published."


def register(bot, group):

    initialize()

    @tasks.loop(minutes=5)
    async def monitor():

        try:

            with closing(events.connect()) as db:

                rows = db.execute("""
                    SELECT guild_id, id
                    FROM giveaway_events
                    WHERE status='DRAWN'
                """).fetchall()

            for guild, event_id in rows:

                try:

                    event = events.get(
                        guild, event_id
                    )

                    result = latest_draw(event_id)

                    if not result:
                        continue

                    if result["status"] != "PENDING":
                        continue

                    number = result["draw_number"]

                    deadline = datetime.fromisoformat(
                        result["claim_deadline"]
                    )

                    if now() >= deadline:

                        embed = discord.Embed(
                            title="⏰ Giveaway claim expired",
                            description=(
                                f"**{admin.safe(event['name'])}**\n"
                                "The prize claim period has ended. "
                                "An administrator may conduct "
                                "a redraw."
                            ),
                            color=0xF59E0B
                        )

                        await publish(
                            bot, guild, event_id,
                            f"expired-{number}",
                            embed
                        )

                        continue

                    embed = (messages.winner_embed(event, result)
                             if launch.is_production(guild) else admin.winner_embed(event, result))

                    await publish(
                        bot, guild, event_id,
                        f"winner-{number}", embed
                    )

                except Exception:

                    log.exception(
                        "Giveaway publication failed: %s",
                        event_id
                    )

        except Exception:
            log.exception("Giveaway monitor failed")

    async def start_monitor():

        if not monitor.is_running():
            monitor.start()

    bot.add_listener(
        start_monitor, "on_ready"
    )

    @group.command(
        name="configure",
        description="Set the public giveaway channel"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def configure(
        interaction: discord.Interaction,
        channel: discord.TextChannel
    ):

        if (
            not interaction.guild
            or not interaction.guild.me
            or channel.guild.id != interaction.guild.id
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
                "and Embed Links.",
                ephemeral=True
            )

            return

        with closing(events.connect()) as db, db:

            db.execute("""
                INSERT OR REPLACE
                INTO giveaway_channels
                VALUES (?, ?, ?)
            """, (
                str(interaction.guild_id),
                str(channel.id),
                now().isoformat()
            ))

        await interaction.response.send_message(
            f"Giveaway channel set to {channel.mention}.",
            ephemeral=True
        )

    @group.command(
        name="schedule",
        description="Set the drawing date and Eastern time"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def schedule_command(
        interaction: discord.Interaction,
        event_id: int,
        eastern_time: str
    ):

        try:

            scheduled = schedule(
                interaction.guild_id,
                event_id,
                eastern_time,
                interaction.user.id
            )

            unix = int(scheduled.timestamp())

            message = (
                f"Drawing scheduled for <t:{unix}:F>\n"
                f"<t:{unix}:R>"
            )

        except ValueError as exc:

            message = str(exc)

        await interaction.response.send_message(
            message, ephemeral=True
        )

    @group.command(
        name="countdown",
        description="View the scheduled giveaway countdown"
    )
    async def countdown(
        interaction: discord.Interaction,
        event_id: int
    ):

        try:

            event = events.get(
                interaction.guild_id,
                event_id
            )

            await interaction.response.send_message(
                embed=admin.event_embed(event),
                ephemeral=True,
                allowed_mentions=(
                    discord.AllowedMentions.none()
                )
            )

        except ValueError as exc:

            await interaction.response.send_message(
                str(exc), ephemeral=True
            )

    @group.command(
        name="announce",
        description="Publish giveaway rules and countdown"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def announce(
        interaction: discord.Interaction,
        event_id: int
    ):

        await interaction.response.defer(ephemeral=True)

        try:

            event = events.get(
                interaction.guild_id,
                event_id
            )

            if event["status"] not in (
                "OPEN", "FROZEN"
            ):
                raise ValueError(
                    "Event is not accepting announcements."
                )

            if not event["rules_confirmed"]:
                raise ValueError(
                    "Confirm the eligibility rules first."
                )

            if not event["draw_at"]:
                raise ValueError(
                    "Schedule the drawing first."
                )

            result = await publish(
                bot,
                interaction.guild_id,
                event_id,
                "event-announcement",
                admin.event_embed(event)
            )

        except ValueError as exc:

            result = str(exc)

        await interaction.followup.send(
            result, ephemeral=True
        )

    @group.command(
        name="result",
        description="Recover a recorded giveaway winner"
    )
    async def result_command(
        interaction: discord.Interaction,
        event_id: int
    ):

        try:

            event = events.get(
                interaction.guild_id,
                event_id
            )

            result = latest_draw(event_id)

            if not result:
                raise ValueError(
                    "No drawing has been recorded."
                )

            embed = (messages.winner_embed(event, result)
                     if launch.is_production(interaction.guild_id)
                     else admin.winner_embed(event, result))

            embed.add_field(
                name="Claim status",
                value=result["status"],
                inline=False
            )

            await interaction.response.send_message(
                embed=embed,
                ephemeral=True,
                allowed_mentions=(
                    discord.AllowedMentions.none()
                )
            )

        except ValueError as exc:

            await interaction.response.send_message(
                str(exc), ephemeral=True
            )
