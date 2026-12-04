import asyncio
import logging

import discord
from discord import app_commands

import league_intelligence as intel

GREEN = 0x39FF14
log = logging.getLogger("league_intelligence")


def fmt(value, suffix=""):
    return (
        "N/A" if value is None
        else f"{value:.2f}{suffix}"
    )


def safe(value):
    return discord.utils.escape_markdown(str(value))


def register(group, clan_tag):

    async def clan_autocomplete(
        interaction: discord.Interaction,
        current: str
    ):

        report = await asyncio.to_thread(
            intel.collect, clan_tag
        )

        if not report:
            return []

        return [
            app_commands.Choice(
                name=t["name"][:100],
                value=t["tag"]
            )
            for t in report["ranked"]
            if t["tag"] != clan_tag
            and (
                current.casefold() in t["name"].casefold()
                or current.casefold() in t["tag"].casefold()
            )
        ][:25]

    async def deliver(
        interaction, public, builder, *args
    ):

        await interaction.response.defer(
            ephemeral=not public,
            thinking=True
        )

        try:

            report = await asyncio.to_thread(
                intel.collect, clan_tag
            )

            if not report:
                await interaction.followup.send(
                    "No CWL records available.",
                    ephemeral=not public
                )
                return

            embed = builder(report, *args)

            coverage = report["failures"]

            footer = (
                "Provisional archived data | "
                + report["updated"][:19]
                + " UTC"
            )

            if coverage is None or coverage > 0:
                footer += " | Coverage needs verification"

            embed.set_footer(text=footer)

            await interaction.followup.send(
                embed=embed,
                ephemeral=not public,
                allowed_mentions=discord.AllowedMentions.none()
            )

        except ValueError as exc:

            await interaction.followup.send(
                str(exc), ephemeral=True
            )

        except Exception:

            log.exception("League intelligence failed")

            await interaction.followup.send(
                "Unable to generate league intelligence.",
                ephemeral=True
            )

    def opponent(report, clan):

        matches = intel.find_clan(report, clan)

        if len(matches) != 1:
            raise ValueError(
                "Select a clan using autocomplete "
                "or enter its exact clan tag."
            )

        return matches[0]

    def scout_embed(report, clan):

        t = opponent(report, clan)

        embed = discord.Embed(
            title=f"🔎 CWL Scout | {safe(t['name'])}",
            description=(
                f"Provisional rank: #{t['rank']}\n"
                f"League stars: {t['total_stars']}\n"
                f"Record: {t['wins']}W "
                f"{t['draws']}D {t['losses']}L"
            ),
            color=GREEN
        )

        fields = [
            ("Attacks recorded", t["attacks"]),
            ("Perfect attacks", t["triples"]),
            ("Triple rate", fmt(t["triple_rate"], "%")),
            ("Average stars", fmt(t["average_stars"])),
            ("Average destruction",
             fmt(t["average_destruction"], "%")),
            ("Attacks defended", t["defenses"]),
            ("Defensive holds", t["holds"]),
            ("Hold rate", fmt(t["hold_rate"], "%")),
            ("Average stars conceded",
             fmt(t["average_conceded"])),
            ("Active attacks remaining",
             t["active_remaining"])
        ]

        for name, value in fields:
            embed.add_field(
                name=name,
                value=str(value),
                inline=True
            )

        leaders = sorted(
            t["players"].values(),
            key=lambda p: (
                -p["triples"],
                -p["stars"],
                p["name"]
            )
        )[:5]

        if leaders:

            lines = [
                f"**{safe(p['name'])}** — "
                f"{p['triples']}/{p['attacks']} triples"
                for p in leaders
            ]

            embed.add_field(
                name="Offensive standouts",
                value="\n".join(lines)[:1024],
                inline=False
            )

        return embed

    def compare_embed(report, clan):

        own = report["teams"][clan_tag]
        enemy = opponent(report, clan)

        embed = discord.Embed(
            title="⚔️ CWL | Clan Comparison",
            description=(
                f"**{safe(own['name'])} vs "
                f"{safe(enemy['name'])}**"
            ),
            color=GREEN
        )

        for t in (own, enemy):

            embed.add_field(
                name=safe(t["name"]),
                value=(
                    f"Rank: #{t['rank']}\n"
                    f"League stars: {t['total_stars']}\n"
                    f"Attacks: {t['attacks']}\n"
                    f"Triples: {t['triples']}\n"
                    f"Triple rate: "
                    f"{fmt(t['triple_rate'], '%')}\n"
                    f"Stars/attack: "
                    f"{fmt(t['average_stars'])}\n"
                    f"Hold rate: "
                    f"{fmt(t['hold_rate'], '%')}\n"
                    f"Defenses: {t['defenses']}"
                ),
                inline=True
            )

        embed.add_field(
            name="Interpretation",
            value=(
                "Early-season rates can be misleading. "
                "Opponent strength, Town Hall matchups "
                "and sample sizes affect comparisons."
            ),
            inline=False
        )

        return embed

    def promotion_embed(
        report, promoted, demoted
    ):

        own = report["teams"][clan_tag]
        count = len(report["teams"])

        if promoted + demoted > count:
            raise ValueError(
                "Promotion and demotion slots exceed "
                "the number of clans."
            )

        embed = discord.Embed(
            title="🏆 BASH NATION | Promotion Watch",
            description=(
                f"Current rank: **#{own['rank']}/{count}**\n"
                f"League stars: **{own['total_stars']}**\n"
                f"Completed wars: "
                f"{own['completed']}/{report['total_rounds']}"
            ),
            color=GREEN
        )

        if promoted:

            cutoff = report["ranked"][promoted - 1]

            gap = (
                cutoff["total_stars"] - own["total_stars"]
            )

            embed.add_field(
                name="Promotion zone",
                value=(
                    f"Top {promoted} clans\n"
                    f"Current cutoff: "
                    f"{cutoff['total_stars']} stars\n"
                    f"Star gap to cutoff: {gap:+d}"
                ),
                inline=False
            )

        if demoted:

            first = count - demoted + 1

            embed.add_field(
                name="Demotion zone",
                value=f"Positions {first}–{count}",
                inline=False
            )

        bounds = intel.rank_bounds(report, clan_tag)

        if bounds and report["failures"] == 0:

            best, worst = bounds

            embed.add_field(
                name="Conservative finishing bounds",
                value=(
                    f"Best rank bound: #{best}\n"
                    f"Worst rank bound: #{worst}\n"
                    f"Season star bounds: "
                    f"{own['minimum_total']}–"
                    f"{own['maximum_total']}"
                ),
                inline=False
            )

        else:

            embed.add_field(
                name="Finishing bounds",
                value=(
                    "Unavailable until data coverage "
                    "and war size can be verified."
                ),
                inline=False
            )

        for t in report["ranked"]:

            ceiling = t["maximum_total"]

            embed.add_field(
                name=f"#{t['rank']} | {safe(t['name'])}",
                value=(
                    f"Current: {t['total_stars']} stars\n"
                    f"Upper bound: "
                    f"{ceiling if ceiling is not None else 'N/A'}"
                ),
                inline=True
            )

        embed.add_field(
            name="Important",
            value=(
                "These are conservative mathematical "
                "bounds, not predicted outcomes. "
                "Clans cannot all achieve their maximum "
                "simultaneously. Promotion slots are "
                "user-supplied and must match game rules."
            ),
            inline=False
        )

        return embed

    @group.command(
        name="scout",
        description="Analyze a rival CWL clan"
    )
    @app_commands.autocomplete(clan=clan_autocomplete)
    async def scout(
        interaction: discord.Interaction,
        clan: str,
        public: bool = False
    ):
        await deliver(
            interaction, public, scout_embed, clan
        )

    @group.command(
        name="compare",
        description="Compare BashNation with a CWL rival"
    )
    @app_commands.autocomplete(clan=clan_autocomplete)
    async def compare(
        interaction: discord.Interaction,
        clan: str,
        public: bool = False
    ):
        await deliver(
            interaction, public, compare_embed, clan
        )

    @group.command(
        name="promotion",
        description="Analyze CWL finishing and promotion scenarios"
    )
    @app_commands.describe(
        promoted="Promotion slots shown in your CWL game",
        demoted="Demotion slots shown in your CWL game"
    )
    async def promotion(
        interaction: discord.Interaction,
        promoted: app_commands.Range[int, 0, 7],
        demoted: app_commands.Range[int, 0, 7],
        public: bool = False
    ):
        await deliver(
            interaction, public, promotion_embed,
            promoted, demoted
        )
