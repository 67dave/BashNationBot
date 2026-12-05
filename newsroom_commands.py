import sqlite3
import discord

from pathlib import Path
from datetime import datetime, timezone, timedelta
from discord import app_commands

DB = Path(__file__).resolve().parent / "data" / "clan.db"

GREEN = 0x39FF14


def stories(mode, limit=8):

    cutoff = (
        datetime.now(timezone.utc)
        - timedelta(hours=24)
    ).isoformat()

    query = """
        SELECT category, headline, narrative,
               discovered_at, priority
        FROM newsroom_stories
    """

    params = []

    if mode in ("headlines", "brief"):
        query += " WHERE discovered_at >= ?"
        params.append(cutoff)

    elif mode == "spotlight":
        query += """
            WHERE category IN (
                'perfect_attack',
                'defensive_hold',
                'scoring_contribution'
            )
        """

    if mode in ("headlines", "brief"):
        query += """
            ORDER BY priority DESC,
                     discovered_at DESC
        """
    else:
        query += """
            ORDER BY discovered_at DESC,
                     priority DESC
        """

    query += " LIMIT ?"
    params.append(limit)

    with sqlite3.connect(
        DB.as_uri() + "?mode=ro",
        uri=True, timeout=10
    ) as db:
        return db.execute(query, params).fetchall()


def register(bot):

    group = app_commands.Group(
        name="newsroom",
        description="BashNation sports newsroom"
    )

    async def deliver(interaction, mode, public):

        titles = {
            "latest": "Latest Stories",
            "headlines": "Top Headlines",
            "spotlight": "Player Spotlight",
            "brief": "Editorial Briefing"
        }

        embed = discord.Embed(
            title=f"BNSN | {titles[mode]}",
            color=GREEN
        )

        rows = stories(mode)

        if not rows:
            embed.description = (
                "No matching stories have been "
                "archived yet."
            )

        for category, title, text, date, priority in rows:

            embed.add_field(
                name=discord.utils.escape_markdown(
                    title
                )[:256],
                value=discord.utils.escape_markdown(
                    text
                )[:600],
                inline=False
            )

        embed.set_footer(
            text=(
                "BashNation Newsroom | Archived "
                "battle developments, not live scores"
            )
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=not public,
            allowed_mentions=discord.AllowedMentions.none()
        )

    @group.command(
        description="Latest archived battle stories"
    )
    async def latest(
        interaction: discord.Interaction,
        public: bool = False
    ):
        await deliver(interaction, "latest", public)

    @group.command(
        description="Top stories discovered in the last 24 hours"
    )
    async def headlines(
        interaction: discord.Interaction,
        public: bool = False
    ):
        await deliver(interaction, "headlines", public)

    @group.command(
        description="Recognize individual player achievements"
    )
    async def spotlight(
        interaction: discord.Interaction,
        public: bool = False
    ):
        await deliver(interaction, "spotlight", public)

    @group.command(
        description="Prepare a verified editorial briefing"
    )
    async def brief(
        interaction: discord.Interaction,
        public: bool = False
    ):
        await deliver(interaction, "brief", public)

    import daily_publication
    daily_publication.register(bot, group)

    bot.tree.add_command(group)
