import asyncio
import logging
import math

import discord
from discord import app_commands

import war_intelligence as intelligence
import war_messages

GREEN = 0x39FF14
log = logging.getLogger("war_intelligence_commands")


def safe(value):
    return discord.utils.escape_markdown(
        str(value or "Unknown")
    )


def metric(value, suffix=""):
    if value is None:
        return "N/A"
    return f"{value:.2f}{suffix}"


def base_embed(report, title):

    own = report["own"]
    enemy = report["opponent"]

    embed = discord.Embed(
        title=title,
        description=(
            f"**{safe(own['name'])} vs "
            f"{safe(enemy['name'])}**\n"
            f"⭐ **{own['score']} – {enemy['score']}**"
        ),
        color=GREEN
    )

    if not report["score_verified"]:
        embed.description += (
            "\n⚠️ Attack history could not be fully "
            "reconciled with the recorded scores."
        )

    embed.set_footer(
        text=(
            "Archived data: "
            + report["updated_at"][:19]
            + " UTC | "
            + (
                "Star totals reconciled"
                if report["score_verified"]
                else "Verification incomplete"
            )
        )
    )

    return embed


def build_analysis(report):

    embed = base_embed(
        report, "📊 BASH NATION | Battle Analysis"
    )

    for key in ("own", "opponent"):

        team = report[key]

        embed.add_field(
            name=safe(team["name"]),
            value=(
                f"Score: **{team['score']}** stars\n"
                f"Attacks used: {team['attacks']}\n"
                f"Attacks remaining: {team['remaining']}\n"
                f"{war_messages.triples_line(report, key, team)}"
                f"Triple rate: "
                f"{metric(team['triple_rate'], '%')}\n"
                f"Average stars: "
                f"{metric(team['average_stars'])}\n"
                f"Average attack destruction: "
                f"{metric(team['average_destruction'], '%')}\n"
                f"Longest triple streak: "
                f"{team['longest_triple_streak']}"
            ),
            inline=False
        )

    if report["score_verified"]:

        embed.add_field(
            name="Battle Developments",
            value=(
                f"Star-based lead changes: "
                f"{report['lead_changes']}\n"
                f"Equalizers: {report['equalizers']}\n"
                f"BashNation star margin: "
                f"{report['star_margin']:+d}"
            ),
            inline=False
        )

    return embed


EVENT_LABELS = {
    "perfect_attack": "Perfect attack",
    "scoring_cleanup": "Scoring cleanup",
    "equalizer": "Equalizer",
    "lead_change": "Lead change",
    "takes_lead": "Takes the lead"
}


def attack_field(embed, attack, report):

    own = attack["side"] == report["own"]["tag"]

    marker = "🟢" if own else "⚔️"

    events = [
        EVENT_LABELS[event]
        for event in attack["events"]
        if event in EVENT_LABELS
    ]

    if attack["stars"] == 3 and attack["new_stars"] == 0:
        events = [
            "Triple on a cleared base" if e == "Perfect attack" else e
            for e in events
        ]

    stars = attack["stars"]
    new = attack["new_stars"]

    detail = (
        f"Against: {safe(attack['defender'])}\n"
        f"⭐ {stars} "
        f"{intelligence.plural(stars, 'star')}"
        f" | {attack['destruction']}%\n"
        f"+{new} new "
        f"{intelligence.plural(new, 'star')}\n"
        f"Score: {attack['our_score']} – "
        f"{attack['enemy_score']}"
    )

    if events:
        detail += "\n**" + " • ".join(events) + "**"

    embed.add_field(
        name=(
            f"{marker} #{attack['order']} | "
            f"{safe(attack['player'])}"
        )[:256],
        value=detail[:1024],
        inline=False
    )


def build_timeline(report, page=1):

    embed = base_embed(
        report, "⚔️ BASH NATION | Battle Timeline"
    )

    if not report["score_verified"]:
        embed.description += (
            "\nTimeline withheld because the "
            "attack sequence is not fully verified."
        )
        return embed

    attacks = report["timeline"]

    if not attacks:
        embed.description += "\nNo attacks recorded yet."
        return embed

    page_size = 8
    pages = max(1, math.ceil(len(attacks) / page_size))

    if page < 1 or page > pages:
        embed.description += (
            f"\nInvalid page. Choose 1–{pages}."
        )
        return embed

    start = (page - 1) * page_size

    embed.description += (
        f"\n{len(attacks)} recorded attacks "
        f"| Page {page}/{pages}"
    )

    for attack in attacks[start:start + page_size]:
        attack_field(embed, attack, report)

    return embed


def build_highlights(report):

    embed = base_embed(
        report, "🔥 BASH NATION | Battle Highlights"
    )

    if not report["score_verified"]:
        embed.description += (
            "\nHighlights withheld until the "
            "attack sequence can be reconciled."
        )
        return embed

    own_tag = report["own"]["tag"]

    selected = []

    for attack in report["timeline"]:

        events = attack["events"]

        turning_point = any(
            event in events
            for event in (
                "lead_change",
                "equalizer",
                "takes_lead"
            )
        )

        own_highlight = (
            attack["side"] == own_tag
            and any(
                event in events
                for event in (
                    "perfect_attack",
                    "scoring_cleanup"
                )
            )
        )

        if turning_point or own_highlight:
            selected.append(attack)

    if not selected:
        embed.description += (
            "\nNo qualifying highlights recorded yet."
        )
        return embed

    embed.description += (
        f"\nShowing the latest "
        f"{min(8, len(selected))} of "
        f"{len(selected)} highlights."
    )

    for attack in selected[-8:]:
        attack_field(embed, attack, report)

    return embed


def build_outlook(report):

    embed = base_embed(
        report, "🎯 BASH NATION | Battle Outlook"
    )

    for key in ("own", "opponent"):

        team = report[key]

        value = (
            f"Current stars: {team['score']}\n"
            f"Attacks remaining: {team['remaining']}\n"
        )

        if report["score_verified"]:

            ceiling = war_messages.ceiling(report, key, team)

            value += (
                f"Theoretical star ceiling: "
                f"**{ceiling}**\n"
                f"Potential additional stars: "
                f"{max(0, ceiling - team['score'])}"
            )

        else:
            value += "Scoring ceiling unavailable."

        embed.add_field(
            name=safe(team["name"]),
            value=value,
            inline=False
        )

    if report["score_verified"]:

        own = report["own"]
        enemy = report["opponent"]

        proven = (report.get("facts") or {}).get("certain")

        if proven:
            outlook = f"🔒 **{safe(proven[0])}**\n{safe(proven[1])}"

        elif (
            own["score"]
            > enemy["maximum_possible_stars"]
        ):
            outlook = (
                "BashNation's current star total exceeds "
                "the opponent's theoretical ceiling."
            )

        elif (
            enemy["score"]
            > own["maximum_possible_stars"]
        ):
            outlook = (
                "The opponent's current star total "
                "exceeds BashNation's theoretical ceiling."
            )

        else:
            outlook = (
                "Still open: neither clan has "
                "mathematically secured the result."
                if report.get("facts") else
                "A star-based victory has not been "
                "mathematically secured."
            )

        embed.add_field(
            name="Victory Outlook",
            value=outlook,
            inline=False
        )

    embed.add_field(
        name="Important",
        value=(
            "Scoring ceilings assume optimal remaining "
            "attacks. They are not victory predictions. "
            "Destruction can decide tied star totals."
        ),
        inline=False
    )

    return embed


def register(group, clan_tag):

    async def deliver(
        interaction, public, builder, *args
    ):

        await interaction.response.defer(
            ephemeral=not public,
            thinking=True
        )

        try:

            report = await asyncio.to_thread(
                war_messages.current,
                intelligence,
                clan_tag
            )

            if not report:
                await interaction.followup.send(
                    "No active war found.",
                    ephemeral=not public
                )
                return

            embed = builder(report, *args)

            await interaction.followup.send(
                embed=embed,
                ephemeral=not public,
                allowed_mentions=(
                    discord.AllowedMentions.none()
                )
            )

        except Exception:
            log.exception("War intelligence command failed")

            await interaction.followup.send(
                "Unable to generate battle intelligence. "
                "Please check the bot logs.",
                ephemeral=True
            )

    @group.command(
        name="analysis",
        description="Analyze current battle performance"
    )
    @app_commands.describe(
        public="Share the results publicly"
    )
    async def analysis(
        interaction: discord.Interaction,
        public: bool = False
    ):
        await deliver(
            interaction, public, build_analysis
        )

    @group.command(
        name="timeline",
        description="Show chronological battle developments"
    )
    @app_commands.describe(
        page="Timeline page number",
        public="Share the results publicly"
    )
    async def timeline(
        interaction: discord.Interaction,
        page: app_commands.Range[int, 1, 100] = 1,
        public: bool = False
    ):
        await deliver(
            interaction, public, build_timeline, page
        )

    @group.command(
        name="highlights",
        description="Show important attacks and turning points"
    )
    @app_commands.describe(
        public="Share the results publicly"
    )
    async def highlights(
        interaction: discord.Interaction,
        public: bool = False
    ):
        await deliver(
            interaction, public, build_highlights
        )

    @group.command(
        name="outlook",
        description="Analyze remaining scoring opportunities"
    )
    @app_commands.describe(
        public="Share the results publicly"
    )
    async def outlook(
        interaction: discord.Interaction,
        public: bool = False
    ):
        await deliver(
            interaction, public, build_outlook
        )
