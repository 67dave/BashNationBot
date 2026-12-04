import asyncio
import logging

import discord
from discord import app_commands

import player_intelligence as intel

GREEN = 0x39FF14
log = logging.getLogger("player_intelligence")


def fmt(value, suffix=""):
    return (
        "N/A" if value is None
        else f"{value:.2f}{suffix}"
    )


def safe(value):
    return discord.utils.escape_markdown(str(value))


def register(bot, clan_tag):

    group = app_commands.Group(
        name="player",
        description="BashNation player intelligence"
    )

    modes = [
        app_commands.Choice(name="All wars", value="all"),
        app_commands.Choice(name="CWL", value="cwl"),
        app_commands.Choice(
            name="Regular wars", value="regular"
        )
    ]

    async def respond(
        interaction, player, mode, public, view
    ):

        await interaction.response.defer(
            ephemeral=not public,
            thinking=True
        )

        players = await asyncio.to_thread(
            intel.collect, clan_tag, mode
        )

        matches = intel.find_player(players, player)

        if not matches:
            await interaction.followup.send(
                "No matching player in our recorded wars.",
                ephemeral=not public
            )
            return

        if len(matches) != 1:

            names = "\n".join(
                f"{safe(p['name'])} ({p['tag']})"
                for p in matches[:15]
            )

            await interaction.followup.send(
                "Multiple matches. Use a player tag:\n"
                + names,
                ephemeral=not public,
                allowed_mentions=discord.AllowedMentions.none()
            )
            return

        p = matches[0]

        embed = discord.Embed(
            title=f"{safe(p['name'])} | {view}",
            description=(
                f"Player: {p['tag']}\n"
                f"War filter: {mode}"
            ),
            color=GREEN
        )

        if view == "Offensive Performance":

            fields = [
                ("Recorded wars", p["wars"]),
                ("Attacks used", p["attacks"]),
                ("Perfect attacks", p["triples"]),
                ("Triple rate", fmt(p["triple_rate"], "%")),
                ("Average stars", fmt(p["average_stars"])),
                ("Average destruction",
                 fmt(p["average_destruction"], "%")),
                ("Stars added", p["new_stars"]),
                ("Higher TH attacks", p["higher_th"]),
                ("Higher TH triples", p["higher_th_triples"]),
                ("Equal TH attacks", p["equal_th"]),
                ("Lower TH attacks", p["lower_th"]),
                ("Completed-war attack usage",
                 fmt(p["reliability"], "%")),
                ("Recorded missed attacks", p["missed"])
            ]

        elif view == "Defensive Performance":

            fields = [
                ("Attacks defended", p["defenses"]),
                ("Attacks held below 3 stars", p["holds"]),
                ("Defensive hold rate",
                 fmt(p["hold_rate"], "%")),
                ("Average stars conceded",
                 fmt(p["average_stars_conceded"]))
            ]

        else:

            fields = [
                ("Recorded perfect attacks", p["triples"]),
                ("Latest completed-war streak",
                 p["current_streak"]),
                ("Longest completed-war streak",
                 p["longest_streak"])
            ]

        for name, value in fields:
            embed.add_field(
                name=name,
                value=str(value),
                inline=True
            )

        embed.set_footer(
            text=(
                "Recorded wars only. History may be "
                "incomplete. Streaks use completed wars "
                "ordered by war end."
            )
        )

        await interaction.followup.send(
            embed=embed,
            ephemeral=not public,
            allowed_mentions=discord.AllowedMentions.none()
        )

    @group.command(
        name="stats",
        description="View historical player performance"
    )
    @app_commands.choices(mode=modes)
    async def stats(
        interaction: discord.Interaction,
        player: str,
        mode: str = "all",
        public: bool = False
    ):
        await respond(
            interaction, player, mode,
            public, "Offensive Performance"
        )

    @group.command(
        name="defense",
        description="View historical defensive performance"
    )
    @app_commands.choices(mode=modes)
    async def defense(
        interaction: discord.Interaction,
        player: str,
        mode: str = "all",
        public: bool = False
    ):
        await respond(
            interaction, player, mode,
            public, "Defensive Performance"
        )

    @group.command(
        name="streaks",
        description="View recorded perfect attack streaks"
    )
    @app_commands.choices(mode=modes)
    async def streaks(
        interaction: discord.Interaction,
        player: str,
        mode: str = "all",
        public: bool = False
    ):
        await respond(
            interaction, player, mode,
            public, "Perfect Attack Streaks"
        )

    @group.command(
        name="leaderboard",
        description="Rank historical player contributions"
    )
    @app_commands.choices(mode=modes)
    @app_commands.choices(metric=[
        app_commands.Choice(
            name="Stars contributed", value="new_stars"
        ),
        app_commands.Choice(
            name="Perfect attacks", value="triples"
        ),
        app_commands.Choice(
            name="Triple rate", value="triple_rate"
        ),
        app_commands.Choice(
            name="Defensive holds", value="holds"
        ),
        app_commands.Choice(
            name="Longest streak", value="longest_streak"
        )
    ])
    async def leaderboard(
        interaction: discord.Interaction,
        metric: str = "new_stars",
        mode: str = "all",
        public: bool = False
    ):

        await interaction.response.defer(
            ephemeral=not public,
            thinking=True
        )

        players = await asyncio.to_thread(
            intel.collect, clan_tag, mode
        )

        eligible = [
            p for p in players.values()
            if p.get(metric) is not None
            and p[metric] > 0
        ]

        if metric == "triple_rate":
            eligible = [
                p for p in eligible
                if p["attacks"] >= 5
            ]

        ranked = sorted(
            eligible,
            key=lambda p: (-p[metric], p["tag"])
        )

        embed = discord.Embed(
            title="BASH NATION | Player Leaderboard",
            description=(
                f"Metric: {metric.replace('_', ' ').title()}"
                f"\nWar filter: {mode}"
            ),
            color=GREEN
        )

        if not ranked:
            embed.description += (
                "\nNot enough recorded data yet."
            )

        previous = None
        rank = 0

        for index, p in enumerate(ranked[:10], 1):

            value = p[metric]

            if value != previous:
                rank = index

            previous = value

            displayed = (
                fmt(value, "%")
                if metric == "triple_rate"
                else str(value)
            )

            embed.add_field(
                name=f"#{rank} | {safe(p['name'])}",
                value=(
                    f"**{displayed}**\n"
                    f"{p['attacks']} attacks recorded"
                ),
                inline=False
            )

        embed.set_footer(
            text=(
                "Recorded history; includes former members. "
                "Triple rate requires at least 5 attacks."
            )
        )

        await interaction.followup.send(
            embed=embed,
            ephemeral=not public,
            allowed_mentions=discord.AllowedMentions.none()
        )

    @group.error
    async def on_error(interaction, error):
        log.error("Player command failed: %s", error)

        message = "Unable to retrieve player intelligence."

        if interaction.response.is_done():
            await interaction.followup.send(
                message, ephemeral=True
            )
        else:
            await interaction.response.send_message(
                message, ephemeral=True
            )

    bot.tree.add_command(group)
