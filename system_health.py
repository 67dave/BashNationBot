import os
import sqlite3
import discord

from pathlib import Path
from datetime import datetime, timezone
from discord import app_commands

import ai_commentary
import bot_store

ROOT = Path(__file__).resolve().parent
DB = ROOT / "data" / "clan.db"
STARTED = datetime.now(timezone.utc)
VERSION = "0.9D"


def age(value):

    try:
        timestamp = datetime.fromisoformat(value)

        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(
                tzinfo=timezone.utc
            )

        seconds = max(
            0,
            int(
                (
                    datetime.now(timezone.utc)
                    - timestamp
                ).total_seconds()
            )
        )

        hours, remainder = divmod(seconds, 3600)
        minutes = remainder // 60

        return f"{hours}h {minutes}m ago"

    except Exception:
        return "Unknown"


def register(bot):

    group = app_commands.Group(
        name="bot",
        description="BashNation system administration"
    )

    @group.command(
        description="Check BashNation system health"
    )
    @app_commands.checks.has_permissions(
        manage_guild=True
    )
    async def health(
        interaction: discord.Interaction
    ):

        embed = discord.Embed(
            title="BASH NATION | System Health",
            color=0x39FF14
        )

        def field(name, value):
            embed.add_field(
                name=name,
                value=str(value)[:1024],
                inline=False
            )

        field("Software version", VERSION)

        field(
            "Discord connection",
            f"Connected | {bot.latency * 1000:.0f} ms"
        )

        field(
            "Bot process started",
            age(STARTED.isoformat())
        )

        field(
            "Database size",
            f"{DB.stat().st_size / 1048576:.2f} MB"
        )

        with sqlite3.connect(
            DB.as_uri() + "?mode=ro",
            uri=True, timeout=10
        ) as db:

            checks = db.execute("""
                SELECT category, success,
                       checked_at, detail
                FROM tracking_checks
                WHERE id IN (
                    SELECT MAX(id)
                    FROM tracking_checks
                    GROUP BY category
                )
                ORDER BY category
            """).fetchall()

            lines = []

            for category, success, checked, detail in checks:

                icon = "✅" if success else "⚠️"

                lines.append(
                    f"{icon} {category}: "
                    f"{age(checked)}"
                )

            field(
                "Latest recorded collection checks",
                "\n".join(lines) or "No checks recorded"
            )

            tables = [
                ("wars", "Archived wars"),
                ("cwl_wars", "CWL matchups"),
                ("player_profile_history", "Player profiles"),
                ("player_upgrade_history", "Detected upgrades"),
                ("newsroom_stories", "Newsroom stories"),
                ("ai_generations", "AI requests")
            ]

            counts = []

            for table, label in tables:

                exists = db.execute("""
                    SELECT 1 FROM sqlite_master
                    WHERE type='table' AND name=?
                """, (table,)).fetchone()

                if exists:

                    count = db.execute(
                        f"SELECT COUNT(*) FROM {table}"
                    ).fetchone()[0]

                    counts.append(f"{label}: {count}")

                else:
                    counts.append(f"{label}: Unavailable")

            with bot_store.read(timeout=10) as sent:

                for table, label in (
                    ("commentary_events", "Detailed announcements"),
                    ("summary_events", "Summary announcements")
                ):
                    total = sent.execute(
                        f"SELECT COUNT(*) FROM {table}"
                    ).fetchone()[0]
                    counts.append(f"{label}: {total}")

            field("Historical archive", "\n".join(counts))

        backups = list(
            (ROOT / "backups").glob("clan-*.db")
        )

        if backups:

            latest = max(
                backups,
                key=lambda p: p.stat().st_mtime
            )

            timestamp = datetime.fromtimestamp(
                latest.stat().st_mtime,
                tz=timezone.utc
            )

            field(
                "Latest local backup",
                age(timestamp.isoformat())
            )

        else:
            field("Latest local backup", "⚠️ None found")

        config = ai_commentary.settings()
        usage = ai_commentary.usage()

        field(
            "AI configuration",
            (
                f"API key: "
                f"{'Configured' if config['key'] else 'Missing'}"
                f"\nModel: {config['model']}"
                f"\nAutomatic AI: "
                f"{'Enabled' if config['enabled'] else 'Disabled'}"
                f"\nMonthly estimated usage: "
                f"${usage['estimated_cost']:.6f}"
                f" / ${config['budget']:.2f}"
                f"\nRequests today: "
                f"{usage['daily_requests']}"
                f" / {config['daily_limit']}"
            )
        )

        embed.set_footer(
            text=(
                "Recorded checks only | Backup integrity "
                "and live API availability not tested"
            )
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none()
        )

    @group.command(
        description="View the installed software version"
    )
    async def version(
        interaction: discord.Interaction
    ):

        await interaction.response.send_message(
            f"BashNation Bot v{VERSION}\n"
            "Autonomous Newsroom and System Monitoring",
            ephemeral=True
        )

    bot.tree.add_command(group)
