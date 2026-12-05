"""Interactive BashNation giveaway eligibility."""

import asyncio

import discord
from discord import app_commands

import giveaway_eligibility as eligibility
import live_feed

GREEN = 0x39FF14


def safe(value):
    return live_feed.safe(value)


def progress(value, target):

    filled = min(
        10, int(10 * value / target)
    ) if target else 0

    return "█" * filled + "░" * (10-filled)


def player_embed(p, data):

    color = (
        GREEN if p["eligible"]
        else 0xF59E0B
    )

    embed = discord.Embed(
        title="🎁 BashNation Giveaway Eligibility",
        description=(
            f"**{safe(p['name'])}**\n"
            f"Player tag: {p['tag']}\n"
            f"Giveaway month: {data['month']}"
        ),
        color=color
    )

    required = p["required_wars"]

    if required is not None:

        embed.add_field(
            name="Total war participation",
            value=(
                f"**{p['total']}/{required} wars**\n"
                f"{progress(p['total'], required)}"
            ),
            inline=False
        )

    minimum = data["rules"]["minimum_regular"]

    embed.add_field(
        name="Regular war requirement",
        value=(
            f"**{p['regular']}/{minimum} regular wars**\n"
            f"{progress(p['regular'], minimum)}"
        ),
        inline=False
    )

    embed.add_field(
        name="CWL wars credited",
        value=str(p["cwl"]),
        inline=True
    )

    embed.add_field(
        name="Missed wars",
        value=str(p["missed_wars"]),
        inline=True
    )

    embed.add_field(
        name="Qualification status",
        value=p["status"],
        inline=False
    )

    if p["eligible"]:

        message = (
            "All current requirements satisfied. "
            "Maintain your eligibility until entries close."
        )

    elif p["status"] == "DATA REVIEW REQUIRED":

        message = (
            "War records require administrator review."
        )

    elif not p["current_member"]:

        message = (
            "You are not in the latest recorded clan roster."
        )

    elif required is None:

        message = (
            "The configured missed-war limit "
            "has been exceeded."
        )

    else:

        message = (
            f"Complete at least {p['wars_needed']} "
            "additional wars.\n"
            f"At least {p['regular_needed']} "
            "must be regular wars."
        )

    embed.add_field(
        name="What you need to do",
        value=message,
        inline=False
    )

    embed.set_footer(
        text=(
            "Provisional eligibility | Finalized wars only "
            "| Latest recorded clan roster"
        )
    )

    return embed


def status_embed(data):

    players = [
        p for p in data["players"]
        if p["current_member"]
    ]

    qualified = [
        p for p in players if p["eligible"]
    ]

    pending = [
        p for p in players
        if p["status"] == "NOT YET QUALIFIED"
    ]

    excluded = [
        p for p in players
        if p["status"] == "MISS LIMIT EXCEEDED"
    ]

    embed = discord.Embed(
        title="🎁 BashNation Giveaway Dashboard",
        description=(
            f"**Giveaway month: {data['month']}**\n"
            "Provisional eligibility standings."
        ),
        color=GREEN
    )

    for name, count in (
        ("Recorded members", len(players)),
        ("Currently qualified", len(qualified)),
        ("Working toward eligibility", len(pending)),
        ("Miss limit exceeded", len(excluded)),
        ("Finalized wars recorded", len(data["wars"])),
        ("Data issues", len(data["issues"]))
    ):

        embed.add_field(
            name=name,
            value=str(count),
            inline=True
        )

    embed.add_field(
        name="Missed-war distribution",
        value="\n".join(
            f"{n} missed wars: "
            f"{sum(p['missed_wars'] == n for p in players)}"
            for n in range(5)
        ) + "\n5+ missed wars: " + str(
            sum(p["missed_wars"] >= 5 for p in players)
        ),
        inline=False
    )

    if qualified:

        names = "\n".join(
            f"✅ {safe(p['name'])}"
            for p in qualified
        )

        embed.add_field(
            name="Currently qualified members",
            value=names[:1000],
            inline=False
        )

    else:

        embed.add_field(
            name="Currently qualified members",
            value="Nobody has qualified yet.",
            inline=False
        )

    embed.set_footer(
        text=(
            "Roster observed: "
            + data["roster_observed"]
        )[:2048]
    )

    return embed


def register(group):

    @group.command(
        name="eligibility",
        description="Check personal giveaway qualification"
    )
    async def player_eligibility(
        interaction: discord.Interaction,
        player: str
    ):

        await interaction.response.defer(ephemeral=True)

        data = await asyncio.to_thread(
            eligibility.collect
        )

        query = player.strip().casefold()

        if not query:

            await interaction.followup.send(
                "Enter a player name or tag.",
                ephemeral=True
            )
            return

        matches = [
            p for p in data["players"]
            if p["tag"].casefold().lstrip("#")
            == query.lstrip("#")
        ]

        if not matches:

            matches = [
                p for p in data["players"]
                if p["name"].casefold() == query
            ]

        if not matches:

            matches = [
                p for p in data["players"]
                if query in p["name"].casefold()
            ]

        if not matches:

            await interaction.followup.send(
                "No matching player found.",
                ephemeral=True
            )
            return

        if len(matches) > 1:

            text = "\n".join(
                f"{safe(p['name'])} | {p['tag']}"
                for p in matches[:15]
            )

            await interaction.followup.send(
                "Multiple matches. Search using "
                "the player tag.\n\n" + text,
                ephemeral=True,
                allowed_mentions=(
                    discord.AllowedMentions.none()
                )
            )
            return

        await interaction.followup.send(
            embed=player_embed(matches[0], data),
            ephemeral=True,
            allowed_mentions=(
                discord.AllowedMentions.none()
            )
        )

    @group.command(
        name="status",
        description="View current giveaway qualification totals"
    )
    async def status(
        interaction: discord.Interaction
    ):

        await interaction.response.defer(ephemeral=True)

        data = await asyncio.to_thread(
            eligibility.collect
        )

        await interaction.followup.send(
            embed=status_embed(data),
            ephemeral=True,
            allowed_mentions=(
                discord.AllowedMentions.none()
            )
        )

    @group.command(
        name="requirements",
        description="View the current giveaway qualification rules"
    )
    async def requirements(
        interaction: discord.Interaction
    ):

        rules = eligibility.DEFAULT_RULES

        lines = [
            f"{misses} missed wars: **{wars} wars required**"
            for misses, wars
            in rules["required_wars"].items()
        ]

        embed = discord.Embed(
            title="🎁 Giveaway Qualification Rules",
            description="\n".join(lines),
            color=GREEN
        )

        embed.add_field(
            name="Regular wars",
            value=(
                f"At least {rules['minimum_regular']} "
                "regular wars are required."
            ),
            inline=False
        )

        embed.add_field(
            name="Missed-war penalties",
            value=(
                "Missing one or more required attacks "
                "in a war counts as one missed war. "
                "Individual missed attacks do not "
                "stack penalties."
            ),
            inline=False
        )

        embed.add_field(
            name="Additional conditions",
            value=(
                "CWL counts toward total participation.\n"
                "Wars count after finalization.\n"
                "Current recorded membership is required.\n"
                "Proposed cutoff: five or more missed wars."
            ),
            inline=False
        )

        embed.set_footer(
            text="Provisional rules pending final event approval."
        )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )
