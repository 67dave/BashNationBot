import sqlite3
import asyncio
import logging
from pathlib import Path
from datetime import datetime, timezone

import discord
from discord import app_commands

DB = Path(__file__).resolve().parent / "data/clan.db"
log = logging.getLogger("replay_center")
upload_lock = asyncio.Lock()


def connect():
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    return db


def initialize():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS replay_channels (
            guild_id TEXT PRIMARY KEY,
            channel_id TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS replay_library (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL,
            message_id TEXT NOT NULL UNIQUE,
            submitted_by TEXT NOT NULL,
            player_name TEXT NOT NULL,
            opponent TEXT NOT NULL,
            description TEXT,
            filename TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            bnsn_allowed INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        """)


async def reply(interaction, message):
    await interaction.response.send_message(
        message,
        ephemeral=True,
        allowed_mentions=discord.AllowedMentions.none()
    )


def safe(value):
    return discord.utils.escape_markdown(str(value))


def register(bot):
    initialize()

    group = app_commands.Group(
        name="replay",
        description="BashNation Replay Center"
    )

    @group.command(
        name="configure",
        description="Configure the replay channel"
    )
    @app_commands.guild_only()
    async def configure(
        interaction: discord.Interaction,
        channel: discord.TextChannel
    ):
        if not interaction.user.guild_permissions.manage_guild:
            await reply(
                interaction,
                "Manage Server permission required."
            )
            return

        permissions = channel.permissions_for(
            interaction.guild.me
        )

        if not (
            permissions.view_channel
            and permissions.send_messages
            and permissions.attach_files
            and permissions.embed_links
        ):
            await reply(
                interaction,
                "The bot needs View Channel, Send Messages, "
                "Attach Files and Embed Links permissions."
            )
            return

        with connect() as db:
            db.execute("""
                INSERT INTO replay_channels
                VALUES (?, ?)
                ON CONFLICT(guild_id)
                DO UPDATE SET
                    channel_id=excluded.channel_id
            """, (
                str(interaction.guild_id),
                str(channel.id)
            ))

        await reply(
            interaction,
            f"Replay Center configured: {channel.mention}"
        )

    @group.command(
        name="upload",
        description="Submit a gameplay recording"
    )
    @app_commands.describe(
        video="Your gameplay screen recording",
        player="Clash of Clans player name",
        opponent="Defender or opposing clan",
        bnsn="Allow this recording to be used in BNSN",
        description="Optional details about the attack"
    )
    @app_commands.guild_only()
    async def upload(
        interaction: discord.Interaction,
        video: discord.Attachment,
        player: str,
        opponent: str,
        bnsn: bool = False,
        description: str = ""
    ):
        with connect() as db:
            row = db.execute("""
                SELECT channel_id
                FROM replay_channels
                WHERE guild_id=?
            """, (
                str(interaction.guild_id),
            )).fetchone()

        if not row:
            await reply(
                interaction,
                "Replay Center is not configured."
            )
            return

        channel = interaction.guild.get_channel(
            int(row["channel_id"])
        )

        if not isinstance(channel, discord.TextChannel):
            await reply(
                interaction,
                "Replay channel is unavailable."
            )
            return

        permissions = channel.permissions_for(
            interaction.user
        )

        if not (
            permissions.view_channel
            and permissions.send_messages
        ):
            await reply(
                interaction,
                "You do not have access to submit "
                "to the replay channel."
            )
            return

        extension = Path(video.filename).suffix.lower()

        if extension not in (".mp4", ".mov", ".webm"):
            await reply(
                interaction,
                "Please upload an MP4, MOV or WebM recording."
            )
            return

        limit = min(
            20 * 1024 * 1024,
            interaction.guild.filesize_limit
        )

        if video.size > limit:
            await reply(
                interaction,
                f"Please trim or compress the recording "
                f"to below {limit / 1024 / 1024:.0f} MB."
            )
            return

        if upload_lock.locked():
            await reply(
                interaction,
                "Another replay is uploading. "
                "Please try again shortly."
            )
            return

        await interaction.response.defer(
            ephemeral=True, thinking=True
        )

        async with upload_lock:
            try:
                embed = discord.Embed(
                    title="BASHNATION | REPLAY CENTER",
                    description=(
                        f"**{safe(player[:100])}** "
                        f"vs **{safe(opponent[:100])}**"
                    ),
                    color=0x39FF14,
                    timestamp=datetime.now(timezone.utc)
                )

                if description:
                    embed.add_field(
                        name="Replay details",
                        value=safe(description[:500]),
                        inline=False
                    )

                embed.add_field(
                    name="Submitted by",
                    value=interaction.user.mention,
                    inline=True
                )

                embed.add_field(
                    name="BNSN permission",
                    value="Approved" if bnsn else "Not granted",
                    inline=True
                )

                embed.set_footer(
                    text="Player details supplied by submitter"
                )

                attachment = await video.to_file(
                    filename="replay" + extension
                )

                message = await channel.send(
                    embed=embed,
                    file=attachment,
                    allowed_mentions=discord.AllowedMentions.none()
                )

                with connect() as db:
                    result = db.execute("""
                        INSERT INTO replay_library (
                            guild_id, channel_id,
                            message_id, submitted_by,
                            player_name, opponent,
                            description, filename,
                            size_bytes, bnsn_allowed,
                            created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        str(interaction.guild_id),
                        str(channel.id),
                        str(message.id),
                        str(interaction.user.id),
                        player[:100],
                        opponent[:100],
                        description[:500],
                        video.filename[:200],
                        video.size,
                        int(bnsn),
                        datetime.now(timezone.utc).isoformat()
                    ))

                    replay_id = result.lastrowid

                await interaction.followup.send(
                    f"Replay #{replay_id} saved!\n"
                    f"{message.jump_url}",
                    ephemeral=True
                )

            except Exception:
                log.exception("Replay submission failed")
                await interaction.followup.send(
                    "Replay submission could not be completed. "
                    "Check the replay channel before retrying.",
                    ephemeral=True
                )

    @group.command(
        name="latest",
        description="View recently submitted replays"
    )
    @app_commands.guild_only()
    async def latest(
        interaction: discord.Interaction
    ):
        with connect() as db:
            rows = db.execute("""
                SELECT * FROM replay_library
                WHERE guild_id=?
                ORDER BY id DESC
                LIMIT 20
            """, (
                str(interaction.guild_id),
            )).fetchall()

        lines = ["**BASHNATION | REPLAY LIBRARY**"]

        for row in rows:
            channel = interaction.guild.get_channel(
                int(row["channel_id"])
            )

            if not channel:
                continue

            if not channel.permissions_for(
                interaction.user
            ).view_channel:
                continue

            url = (
                "https://discord.com/channels/"
                f"{row['guild_id']}/"
                f"{row['channel_id']}/"
                f"{row['message_id']}"
            )

            lines.append(
                f"#{row['id']} "
                f"{safe(row['player_name'])} "
                f"vs {safe(row['opponent'])}\n"
                f"{url}"
            )

            if len("\n\n".join(lines)) > 1700:
                lines.pop()
                break

        if len(lines) == 1:
            lines.append("No accessible replays yet.")

        await reply(
            interaction, "\n\n".join(lines)
        )

    @group.command(
        name="featured",
        description="View replays approved for BNSN"
    )
    @app_commands.guild_only()
    async def featured(
        interaction: discord.Interaction
    ):
        with connect() as db:
            rows = db.execute("""
                SELECT * FROM replay_library
                WHERE guild_id=?
                AND bnsn_allowed=1
                ORDER BY id DESC
                LIMIT 20
            """, (
                str(interaction.guild_id),
            )).fetchall()

        lines = ["**BNSN | BROADCAST REPLAY LIBRARY**"]

        for row in rows:
            channel = interaction.guild.get_channel(
                int(row["channel_id"])
            )

            if not channel:
                continue

            if not channel.permissions_for(
                interaction.user
            ).view_channel:
                continue

            url = (
                "https://discord.com/channels/"
                f"{row['guild_id']}/"
                f"{row['channel_id']}/"
                f"{row['message_id']}"
            )

            lines.append(
                f"#{row['id']} "
                f"{safe(row['player_name'])} "
                f"vs {safe(row['opponent'])}\n"
                f"{url}"
            )

            if len("\n\n".join(lines)) > 1700:
                lines.pop()
                break

        if len(lines) == 1:
            lines.append("No accessible approved replays yet.")

        await reply(
            interaction, "\n\n".join(lines)
        )

    bot.tree.add_command(group)
    log.info("Replay Center registered")
