import asyncio
import json
import sqlite3
import logging

from datetime import datetime, timezone
from pathlib import Path

import discord
from discord import app_commands

DB_PATH = Path(__file__).resolve().parent / "data" / "clan.db"
GREEN = 0x39FF14
log = logging.getLogger("cwl_commands")


def connect():
    db = sqlite3.connect(
        DB_PATH.as_uri() + "?mode=ro",
        uri=True,
        timeout=10
    )
    db.row_factory = sqlite3.Row
    return db


def latest_season(db, clan_tag):
    return db.execute("""
        SELECT * FROM cwl_seasons
        WHERE clan_tag=?
        ORDER BY season DESC, last_seen DESC
        LIMIT 1
    """, (clan_tag,)).fetchone()


def latest_standings(clan_tag):
    with connect() as db:
        season = latest_season(db, clan_tag)

        if not season:
            return None

        row = db.execute("""
            SELECT standings_json, observed_at
            FROM cwl_standings_history
            WHERE season_id=?
            ORDER BY observed_at DESC
            LIMIT 1
        """, (season["season_id"],)).fetchone()

        if not row:
            return None

        return {
            "season": season["season"],
            "last_seen": season["last_seen"],
            "changed": row["observed_at"],
            "payload": json.loads(row["standings_json"])
        }


def get_wars(clan_tag):
    with connect() as db:
        season = latest_season(db, clan_tag)

        if not season:
            return None, []

        rows = db.execute("""
            SELECT * FROM cwl_wars
            WHERE season_id=?
            ORDER BY round_number, war_tag
        """, (season["season_id"],)).fetchall()

        return season["season"], [
            dict(row) for row in rows
        ]


def safe_name(name):
    return discord.utils.escape_markdown(
        str(name or "Unknown clan")
    )


def discord_time(value):
    try:
        dt = datetime.strptime(
            value, "%Y%m%dT%H%M%S.%fZ"
        ).replace(tzinfo=timezone.utc)

        return f"<t:{int(dt.timestamp())}:R>"
    except (ValueError, TypeError):
        return "Not available"


def attacks_used(side):
    return sum(
        len(member.get("attacks", []))
        for member in side.get("members", [])
    )


def register(bot, clan_tag):

    group = app_commands.Group(
        name="cwl",
        description="BashNation CWL intelligence"
    )

    @group.command(
        name="standings",
        description="Show provisional CWL league standings"
    )
    @app_commands.describe(
        public="Post publicly instead of privately"
    )
    async def standings(
        interaction: discord.Interaction,
        public: bool = False
    ):
        await interaction.response.defer(
            ephemeral=not public, thinking=True
        )

        data = await asyncio.to_thread(
            latest_standings, clan_tag
        )

        if not data:
            await interaction.followup.send(
                "No CWL standings have been recorded."
            )
            return

        payload = data["payload"]

        embed = discord.Embed(
            title="🏆 BASH NATION | CWL Standings",
            description=(
                f"Season: **{data['season']}**\n"
                "Provisional league rankings\n"
                "Includes ongoing and completed wars."
            ),
            color=GREEN
        )

        for row in payload.get("clans", []):
            own = row["tag"] == clan_tag
            marker = "🟢 " if own else ""

            name = safe_name(row.get("name"))

            embed.add_field(
                name=(
                    f"{marker}#{row['rank']} | {name}"
                ),
                value=(
                    f"⭐ **{row['total_stars']} total stars**\n"
                    f"{row['stars']} earned + "
                    f"{row['bonus_stars']} bonus\n"
                    f"W-D-L: {row['wins']}-"
                    f"{row['draws']}-{row['losses']}\n"
                    f"Cumulative destruction: "
                    f"{row['destruction']:.2f}%\n"
                    f"Active attacks remaining: "
                    f"{row['attacks_remaining']}"
                ),
                inline=False
            )

        failures = payload.get("failed_requests", 0)

        if failures:
            embed.add_field(
                name="⚠️ Data coverage",
                value=(
                    f"Collector reported {failures} "
                    "failures. Rankings may be incomplete."
                ),
                inline=False
            )

        embed.set_footer(
            text=(
                "Standings last changed: "
                + data["changed"][:19]
                + " UTC | Unofficial rankings"
            )
        )

        await interaction.followup.send(
            embed=embed,
            allowed_mentions=discord.AllowedMentions.none()
        )

    @group.command(
        name="scores",
        description="Show scores across active CWL battles"
    )
    @app_commands.describe(
        public="Post publicly instead of privately"
    )
    async def scores(
        interaction: discord.Interaction,
        public: bool = False
    ):
        await interaction.response.defer(
            ephemeral=not public, thinking=True
        )

        season, wars = await asyncio.to_thread(
            get_wars, clan_tag
        )

        active = [
            row for row in wars
            if row["state"] == "inWar"
        ]

        embed = discord.Embed(
            title="⚔️ BASH NATION | CWL Scoreboard",
            description=(
                f"Season: {season or 'Unavailable'}\n"
                f"Active battles recorded: {len(active)}"
            ),
            color=GREEN
        )

        for row in active:
            war = json.loads(row["raw_json"])
            a = war["clan"]
            b = war["opponent"]

            if b["tag"] == clan_tag:
                a, b = b, a

            allowed = (
                war.get("teamSize", 0)
                * war.get("attacksPerMember", 1)
            )

            marker = (
                "🟢 " if clan_tag in (
                    a["tag"], b["tag"]
                ) else ""
            )

            embed.add_field(
                name=(
                    f"{marker}Round {row['round_number']} | "
                    f"{safe_name(a['name'])} vs "
                    f"{safe_name(b['name'])}"
                )[:256],
                value=(
                    f"⭐ **{a.get('stars', 0)} – "
                    f"{b.get('stars', 0)}**\n"
                    f"Destruction: "
                    f"{a.get('destructionPercentage', 0):.2f}%"
                    f" – "
                    f"{b.get('destructionPercentage', 0):.2f}%\n"
                    f"Attacks: {attacks_used(a)}/{allowed}"
                    f" – {attacks_used(b)}/{allowed}\n"
                    f"Ends: {discord_time(row['end_time'])}"
                ),
                inline=False
            )

        if not active:
            embed.description += "\nNo active wars found."

        embed.set_footer(
            text="Latest archived scores; not a live API request."
        )

        await interaction.followup.send(
            embed=embed,
            allowed_mentions=discord.AllowedMentions.none()
        )

    @group.command(
        name="schedule",
        description="Show known BashNation CWL matchups"
    )
    @app_commands.describe(
        public="Post publicly instead of privately"
    )
    async def schedule(
        interaction: discord.Interaction,
        public: bool = False
    ):
        await interaction.response.defer(
            ephemeral=not public, thinking=True
        )

        season, wars = await asyncio.to_thread(
            get_wars, clan_tag
        )

        own = [
            row for row in wars
            if clan_tag in (
                row["clan_tag"], row["opponent_tag"]
            )
        ]

        embed = discord.Embed(
            title="📅 BASH NATION | CWL Schedule",
            description=f"Season: {season or 'Unavailable'}",
            color=GREEN
        )

        for row in own:
            first = row["clan_tag"] == clan_tag

            opponent = (
                row["opponent_name"] if first
                else row["clan_name"]
            )

            us = (
                row["clan_stars"] if first
                else row["opponent_stars"]
            )

            them = (
                row["opponent_stars"] if first
                else row["clan_stars"]
            )

            state = row["state"]

            if state == "warEnded":
                detail = f"Completed | ⭐ {us} – {them}"
            elif state == "inWar":
                detail = (
                    f"⚔️ Battle underway | ⭐ {us} – {them}\n"
                    f"Ends {discord_time(row['end_time'])}"
                )
            elif state == "preparation":
                detail = (
                    "🛡️ Preparation day\n"
                    f"Starts {discord_time(row['start_time'])}"
                )
            else:
                detail = "Status not available"

            embed.add_field(
                name=(
                    f"Round {row['round_number']} | "
                    f"{safe_name(opponent)}"
                ),
                value=detail,
                inline=False
            )

        if not own:
            embed.description += "\nNo matchups recorded."

        embed.set_footer(
            text=(
                "Future opponents appear as the API "
                "makes matchups available."
            )
        )

        await interaction.followup.send(
            embed=embed,
            allowed_mentions=discord.AllowedMentions.none()
        )

    @group.error
    async def cwl_error(interaction, error):
        log.error("CWL command failed: %s", error)

        message = (
            "Unable to retrieve CWL data. "
            "Please check the bot logs."
        )

        if interaction.response.is_done():
            await interaction.followup.send(
                message, ephemeral=True
            )
        else:
            await interaction.response.send_message(
                message, ephemeral=True
            )

    import league_intelligence_commands
    league_intelligence_commands.register(group, clan_tag)

    bot.tree.add_command(group)
