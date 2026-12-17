"""Interactive BNSN Statistics Center."""

import asyncio

import discord
from discord import app_commands

import stats_intelligence as stats
import live_feed

GREEN = 0x39FF14


def safe(value):
    return live_feed.safe(value)


def percent(value):
    return f"{value:.1f}%" if value is not None else "N/A"


def number(value):
    return f"{value:.2f}" if value is not None else "N/A"


def profile(p, data, include_live):

    embed = discord.Embed(
        title="⚔️ BNSN | Player Intelligence",
        description=(
            f"**{safe(p['name'])}**\n"
            f"{safe(p['clan'])} | TH{p['th']}\n"
            f"Player tag: {p['tag']}\n"
            f"CWL season: {data['season']}"
        ),
        color=GREEN
    )

    def add(name, value):
        embed.add_field(
            name=name,
            value=value,
            inline=False
        )

    add(
        "⚔️ Offensive performance",
        f"Rostered wars: {p['wars']}\n"
        f"Attacks used: {p['attacks']}\n"
        f"Missed finalized attacks: {p['missed']}\n"
        f"Stars earned: {p['stars']}\n"
        f"Triples: {p['triples']}\n"
        f"Triple rate: {percent(p['triple_rate'])}\n"
        f"Average stars: {number(p['average_stars'])}\n"
        f"Average destruction: "
        f"{percent(p['average_destruction'])}"
    )

    fastest = p["fastest_triple"]

    add(
        "🏆 Exceptional performances",
        f"Higher TH attacks: {p['higher_attempts']}\n"
        f"Higher TH triples: {p['higher_triples']}\n"
        f"Fastest triple: "
        + (f"{fastest}s" if fastest else "N/A")
    )

    defenses = p["defenses"]

    average = (
        p["defense_destruction"] / defenses
        if defenses else None
    )

    add(
        "🛡️ Defensive performance",
        f"Wars with recorded defense: {defenses}\n"
        f"Defensive holds: {p['holds']}\n"
        f"Average stars conceded: "
        f"{number(p['average_defense_stars'])}\n"
        f"Average destruction conceded: "
        f"{percent(average)}"
    )

    history = []

    for attack in p["history"][-10:]:

        stars = (
            "★" * attack["stars"]
            + "☆" * (3 - attack["stars"])
        )

        state = (
            "FINAL"
            if attack["state"] == "warEnded"
            else "LIVE"
        )

        line = (
            f"R{attack['round']} | "
            f"{stars} | "
            f"{attack['destruction']:.0f}% | "
            f"{safe(attack['opponent'])} "
            f"| {state}"
        )

        if len("\n".join(history + [line])) <= 1000:
            history.append(line)

    add(
        "📋 Recent CWL performances",
        "\n".join(history)
        if history else "No recorded attacks."
    )

    embed.set_footer(
        text=(
            "Includes provisional live results"
            if include_live else
            "Finalized CWL wars only"
        )
        + f" | {data['covered_wars']} clan-war "
          "entries covered"
        + f" | {data['skipped']} excluded"
    )

    return embed


def rankings(players, minimum=2):

    ranked = stats.leaderboard(
        players, minimum_attacks=minimum
    )

    result = []
    previous = None
    rank = 0

    for position, p in enumerate(ranked, 1):

        score = (
            p["average_stars"],
            p["average_destruction"],
            p["attacks"]
        )

        if score != previous:
            rank = position

        result.append((rank, p))
        previous = score

    return result


def leaderboard_embed(
    players, data, label="Entire family",
    include_live=False
):

    embed = discord.Embed(
        title="🏆 BNSN | CWL Leaderboard",
        description=(
            f"**{safe(label)}**\n"
            f"Season: {data['season']}\n"
            "Minimum two recorded attacks."
        ),
        color=GREEN
    )

    ranked = rankings(players)

    lines = []

    for rank, p in ranked[:20]:

        line = (
            f"**#{rank} {safe(p['name'])}** "
            f"({safe(p['clan'])})\n"
            f"{p['stars']}★ / {p['attacks']} attacks "
            f"| {percent(p['triple_rate'])} triples "
            f"| {percent(p['average_destruction'])}"
        )

        lines.append(line)

    if not lines:
        lines = [
            "No players currently meet "
            "the qualification threshold."
        ]

    chunk = []

    for line in lines:

        candidate = "\n\n".join(chunk + [line])

        if len(candidate) > 1000 and chunk:

            embed.add_field(
                name="Offensive rankings",
                value="\n\n".join(chunk),
                inline=False
            )

            chunk = []

        chunk.append(line)

    if chunk:
        embed.add_field(
            name="Offensive rankings",
            value="\n\n".join(chunk),
            inline=False
        )

    embed.set_footer(
        text=(
            "Provisional results included"
            if include_live else
            "Finalized wars only"
        )
        + f" | {len(ranked)} eligible entries"
        + " | Up to 20 displayed"
        + f" | {data['skipped']} wars excluded"
    )

    return embed


def register(bot):

    group = app_commands.Group(
        name="stats",
        description="BNSN family-wide statistics"
    )

    @group.command(
        name="player",
        description="View a player's CWL intelligence"
    )
    async def player(
        interaction: discord.Interaction,
        query: str,
        include_live: bool = False,
        public: bool = False
    ):

        await interaction.response.defer(
            ephemeral=not public
        )

        data = await asyncio.to_thread(
            stats.collect,
            include_live=include_live
        )

        if not query.strip():

            await interaction.followup.send(
                "Enter a player name or tag.",
                ephemeral=True
            )
            return

        matches = stats.find_player(
            data["players"], query
        )

        if not matches:

            await interaction.followup.send(
                "No matching player found in "
                "the covered CWL records.",
                ephemeral=True
            )
            return

        if len(matches) > 1:

            lines = [
                f"{safe(p['name'])} | "
                f"{safe(p['clan'])} | {p['tag']}"
                for p in matches[:15]
            ]

            await interaction.followup.send(
                "Multiple matches. Search again "
                "using the player tag and, if needed, "
                "the clan-specific leaderboard.\n\n"
                + "\n".join(lines),
                ephemeral=True,
                allowed_mentions=(
                    discord.AllowedMentions.none()
                )
            )
            return

        await interaction.followup.send(
            embed=profile(
                matches[0], data, include_live
            ),
            ephemeral=not public,
            allowed_mentions=(
                discord.AllowedMentions.none()
            )
        )

    @group.command(
        name="leaderboard",
        description="Rank CWL offensive performances"
    )
    @app_commands.choices(clan=[
        app_commands.Choice(
            name="Entire family", value="all"
        ),
        app_commands.Choice(
            name="#BashNation", value="#YOURCLANTAG"
        ),
        app_commands.Choice(
            name="Mad RaM", value="#FAMILYCLAN_2"
        ),
        app_commands.Choice(
            name="I Hawks", value="#FAMILYCLAN_3"
        ),
        app_commands.Choice(
            name="The Shadow Gate", value="#FAMILYCLAN_4"
        )
    ])
    async def leaderboard(
        interaction: discord.Interaction,
        clan: str = "all",
        include_live: bool = False,
        public: bool = False
    ):

        await interaction.response.defer(
            ephemeral=not public
        )

        data = await asyncio.to_thread(
            stats.collect,
            include_live=include_live
        )

        players = [
            p for p in data["players"]
            if clan == "all"
            or p["clan_tag"] == clan
        ]

        label = (
            "Entire family"
            if clan == "all"
            else players[0]["clan"]
            if players else clan
        )

        await interaction.followup.send(
            embed=leaderboard_embed(
                players, data, label, include_live
            ),
            ephemeral=not public,
            allowed_mentions=(
                discord.AllowedMentions.none()
            )
        )

    @group.command(
        name="family",
        description="Compare family clan CWL performance"
    )
    async def family(
        interaction: discord.Interaction,
        include_live: bool = False,
        public: bool = False
    ):

        await interaction.response.defer(
            ephemeral=not public
        )

        data = await asyncio.to_thread(
            stats.collect,
            include_live=include_live
        )

        embed = discord.Embed(
            title="📊 BNSN | Family Statistics",
            description=f"CWL season: {data['season']}",
            color=GREEN
        )

        registry = stats.registry()

        for tag, role in registry.items():

            players = [
                p for p in data["players"]
                if p["clan_tag"] == tag
            ]

            if not players:
                continue

            attacks = sum(
                p["attacks"] for p in players
            )

            stars = sum(
                p["stars"] for p in players
            )

            triples = sum(
                p["triples"] for p in players
            )

            rate = (
                100 * triples / attacks
                if attacks else 0
            )

            missed = sum(
                p["missed"] for p in players
            )

            name = safe(players[0]["clan"])

            if role == "family_main":
                name += " | Main family clan"

            embed.add_field(
                name=name,
                value=(
                    f"Rostered accounts: {len(players)}\n"
                    f"Attacks: {attacks}\n"
                    f"Attack stars: {stars}\n"
                    f"Triples: {triples} ({rate:.1f}%)\n"
                    f"Missed finalized attacks: {missed}"
                ),
                inline=False
            )

        embed.set_footer(
            text=(
                "Provisional live results included"
                if include_live else
                "Finalized wars only"
            )
            + " | Attack stars exclude victory bonuses"
            + f" | {data['skipped']} wars excluded"
        )

        await interaction.followup.send(
            embed=embed,
            ephemeral=not public,
            allowed_mentions=(
                discord.AllowedMentions.none()
            )
        )

    bot.tree.add_command(group)
