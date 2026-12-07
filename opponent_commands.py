"""Discord interface for BNSN opponent intelligence."""

import asyncio
import threading
import time

import discord
from discord import app_commands

import around_the_league as atl
import live_threat_intelligence as lt

GREEN = 0x39FF14

HOME = "#YOURCLANTAG"

CHOICES = [
    app_commands.Choice(name=name, value=tag)
    for tag, name in atl.FAMILY.items()
]

CACHE = {
    "reports": None,
    "expires": 0
}

LOCK = threading.Lock()


def reports():

    with LOCK:

        if (
            CACHE["reports"] is None
            or time.monotonic() >= CACHE["expires"]
        ):

            CACHE["reports"] = atl.collect()

            CACHE["expires"] = (
                time.monotonic() + 60
            )

        return CACHE["reports"]


def safe(value):

    return discord.utils.escape_markdown(
        str(value)
    ).replace("@", "@\u200b")


def find_report(tag):

    for report in reports():

        if tag in report["family"]:
            return report

    raise ValueError(
        "No archived CWL group found for this clan."
    )


def next_enemy(report, tag):

    upcoming = report["upcoming"].get(tag)

    if not upcoming:

        raise ValueError(
            "No upcoming preparation war is available."
        )

    return upcoming, upcoming["enemy"]


def embed(title, description):

    result = discord.Embed(
        title=title[:256],
        description=description[:4096],
        color=GREEN,
        timestamp=discord.utils.utcnow()
    )

    result.set_footer(
        text="BNSN | Every attack tells a story."
    )

    return result


def field(result, name, lines):

    text = "\n".join(
        str(line) for line in lines
    ) or "No qualifying records available."

    if len(text) > 1000:

        text = text[:960].rsplit("\n", 1)[0]
        text += "\nAdditional records omitted."

    if len(result) + len(text) + len(name) < 5800:

        result.add_field(
            name=name[:256],
            value=text,
            inline=False
        )


def scout(tag):

    r = find_report(tag)

    upcoming, enemy = next_enemy(r, tag)

    result = embed(
        "BNSN | Behind Enemy Lines",
        f"**{safe(atl.FAMILY[tag])} vs "
        f"{safe(enemy['name'])}**\n"
        f"Round {upcoming['round']}\n"
        "Preparation roster; subject to change."
    )

    stats = r["standings"].get(enemy["tag"])

    if stats:

        rate = (
            100*stats["triples"]/stats["attacks"]
            if stats["attacks"] else 0
        )

        field(result, "Opponent performance", [
            f"Wars: {stats['wars']}",
            f"Wins: {stats['wins']}",
            f"Triple rate: {rate:.1f}%",
            f"Missed attacks: {stats['missed']}"
        ])

    roster = enemy.get("members", [])

    threats = [
        r["players"][(enemy["tag"], m["tag"])]
        for m in roster
        if (enemy["tag"], m["tag"]) in r["players"]
        and r["players"][
            (enemy["tag"], m["tag"])
        ]["attacks"]
    ]

    threats.sort(key=atl.offensive_rank)

    field(result, "Offensive threats", [
        f"**{safe(p['name'])}** — "
        f"{p['triples']}/{p['attacks']} triples"
        f" | {p['higher_triples']} higher-TH triples"
        for p in threats[:10]
    ])

    late = []

    for member in roster:

        p = r["timing_players"].get(
            (enemy["tag"], member["tag"])
        )

        if p and atl.late_count(p):

            late.append(
                f"{safe(p['name'])}: "
                f"{atl.late_count(p)} confirmed late, "
                f"{p['timing']['unknown']} unknown"
            )

    field(result, "Closing-hour watch", late[:10])

    field(result, "Evidence", [
        "Offense: finalized wars only.",
        "Timing: finalized and live observations.",
        "Small samples are not reliable predictions."
    ])

    return result


def threat(tag):

    r = find_report(tag)

    results, issues = lt.collect([r])

    matches = [
        item for item in results
        if item["clan_tag"] == tag
    ]

    if not matches:

        return embed(
            "BNSN | Live Threat Watch",
            "No verified current war assessment.\n"
            "The war may be finished or its data stale."
        )

    if len(matches) != 1:

        raise ValueError(
            "Multiple live wars found; review required."
        )

    w = matches[0]

    result = embed(
        "BNSN | Live Threat Watch",
        f"**{safe(w['clan'])} "
        f"{w['stars']} - {w['enemy_stars']} "
        f"{safe(w['enemy'])}**\n"
        f"Round {w['round']}\n"
        f"**{w['outlook']}**"
    )

    needed = w["stars_needed"]

    field(result, "Battlefield outlook", [
        f"Minutes remaining: {w['minutes_left']}",
        f"Attacks left: {w['remaining']} - "
        f"{w['enemy_remaining']}",
        f"Maximum stars: {w['maximum']} - "
        f"{w['enemy_maximum']}",
        f"Destruction: {w['destruction']:.2f}% - "
        f"{w['enemy_destruction']:.2f}%",
        "New stars to guarantee victory: "
        + (
            str(needed) if needed is not None
            else "Not achievable on stars alone"
        )
    ])

    field(result, "Our remaining attackers", [
        f"{safe(p['name'])} | TH{p['townhallLevel']}"
        for p in w["own_attackers"]
    ] or ["None."])

    field(result, "Remaining opponent threats", [
        f"**{safe(p['name'])}** | TH{p['th']} | "
        + (
            f"{p['triples']}/{p['attacks']} triples"
            if p["attacks"]
            else "No finalized offensive evidence"
        )
        + f" | {p['late']} late"
        + f" | {p['timing_unknown']} unknown"
        for p in w["threats"]
    ] or ["No opponent attacks remaining."])

    field(result, "Data confidence", [
        f"Observed UTC: {w['observed']}",
        "Provisional live assessment.",
        "Star ceilings are not predictions."
    ])

    return result


def league(tag):

    r = find_report(tag)

    result = embed(
        "BNSN | League Watch",
        f"**{safe(atl.FAMILY[tag])} CWL group**\n"
        "Reconstructed finalized standings."
    )

    ordered = sorted(
        r["standings"].items(),
        key=lambda item: (
            -item[1]["league_stars"],
            -item[1]["destruction"]
        )
    )

    lines = []

    previous = None
    rank = 0

    for index, (clan, stats) in enumerate(
        ordered, 1
    ):

        score = (
            stats["league_stars"],
            stats["destruction"]
        )

        if score != previous:
            rank = index

        previous = score

        lines.append(
            f"{rank}. **{safe(r['clans'][clan])}** "
            f"| {stats['league_stars']} stars "
            f"| {stats['wins']}-{stats['losses']}"
            f"-{stats['draws']}"
        )

    field(result, "League standings", lines)

    field(result, "Archive coverage", [
        f"Archived wars: {r['archived']}",
        f"Finalized wars: {r['finalized']}",
        f"Missing released wars: {len(r['missing'])}",
        f"Data issues: {len(r['issues'])}",
        "Standings may differ from official rankings."
    ])

    return result


def unbreakables(tag):

    r = find_report(tag)

    upcoming, enemy = next_enemy(r, tag)

    result = embed(
        "BNSN | The Unbreakables",
        f"**{safe(atl.FAMILY[tag])} vs "
        f"{safe(enemy['name'])}**\n"
        f"Round {upcoming['round']}"
    )

    holds = []
    unknown = 0

    for member in enemy.get("members", []):

        p = r["players"].get(
            (enemy["tag"], member["tag"])
        )

        history = p["defenses"] if p else []

        if not history:

            unknown += 1
            continue

        if any(a["stars"] == 3 for a in history):
            continue

        best = max(
            history,
            key=lambda a: (
                a["stars"],
                a["destruction"]
            )
        )

        holds.append((
            len(history),
            f"**{safe(member['name'])}** "
            f"| TH{member['townhallLevel']} "
            f"| {len(history)} defended wars "
            f"| Best: {best['stars']} stars, "
            f"{best['destruction']}%"
        ))

    holds.sort(reverse=True)

    field(result, "Documented defensive holds", [
        text for count, text in holds
    ])

    field(result, "Evidence", [
        f"Untripled in available records: {len(holds)}",
        f"No defensive evidence: {unknown}",
        "Finalized wars only.",
        "Historical holds do not verify current layouts."
    ])

    return result


def late_watch(tag):

    r = find_report(tag)

    result = embed(
        "BNSN | Against the Clock",
        f"**{safe(atl.FAMILY[tag])} CWL group**\n"
        "Emerging late-attack tendencies."
    )

    players = [
        p for key, p in r["timing_players"].items()
        if key[0] not in atl.FAMILY
        and atl.late_count(p) >= 2
    ]

    players.sort(key=lambda p: (
        -atl.late_count(p),
        -p["timing"]["final_hour"],
        p["tag"]
    ))

    field(result, "Repeat late attackers", [
        f"**{safe(p['name'])}** "
        f"({safe(p['clan'])}) | "
        f"{atl.late_count(p)}/{p['attacks']} late "
        f"| {p['timing']['unknown']} unknown"
        for p in players[:15]
    ])

    upcoming = r["upcoming"].get(tag)

    if upcoming:

        enemy = upcoming["enemy"]

        lines = []

        for member in enemy.get("members", []):

            p = r["timing_players"].get(
                (enemy["tag"], member["tag"])
            )

            if p and atl.late_count(p):

                lines.append(
                    f"{safe(p['name'])} | "
                    f"{atl.late_count(p)} late | "
                    f"{p['timing']['unknown']} unknown"
                )

        field(
            result,
            "Upcoming opponent: " + safe(enemy["name"]),
            lines[:15]
        )

    unknown = sum(
        p["timing"]["unknown"]
        for p in r["timing_players"].values()
    )

    field(result, "Timing confidence", [
        f"Attacks analyzed: {r['timing_attacks']}",
        f"Unknown windows: {unknown}",
        "Late means within the final six hours.",
        "Timing inferred from archived observations.",
        "Not exact attack timestamps."
    ])

    return result


def register(group):

    names = {
        "scout", "threat", "league",
        "unbreakables", "late-watch"
    }

    existing = {
        command.name for command in group.commands
    }

    if names.intersection(existing):

        raise RuntimeError(
            "Opponent command name collision."
        )

    if len(existing) + len(names) > 25:

        raise RuntimeError(
            "Discord war command group limit exceeded."
        )

    async def respond(interaction, builder, clan, public):

        await interaction.response.defer(
            ephemeral=not public,
            thinking=True
        )

        try:

            result = await asyncio.to_thread(
                builder, clan
            )

        except Exception:

            result = embed(
                "BNSN | Intelligence unavailable",
                "No reliable assessment could be generated."
            )

        await interaction.followup.send(
            embed=result,
            ephemeral=not public,
            allowed_mentions=discord.AllowedMentions.none()
        )

    @group.command(
        name="scout",
        description="Scout the upcoming CWL opponent"
    )
    @app_commands.choices(clan=CHOICES)
    async def scout_command(
        interaction: discord.Interaction,
        clan: str = HOME,
        public: bool = False
    ):
        await respond(
            interaction, scout, clan, public
        )

    @group.command(
        name="threat",
        description="Analyze live war threats and star ceilings"
    )
    @app_commands.choices(clan=CHOICES)
    async def threat_command(
        interaction: discord.Interaction,
        clan: str = HOME,
        public: bool = False
    ):
        await respond(
            interaction, threat, clan, public
        )

    @group.command(
        name="league",
        description="View reconstructed CWL group standings"
    )
    @app_commands.choices(clan=CHOICES)
    async def league_command(
        interaction: discord.Interaction,
        clan: str = HOME,
        public: bool = False
    ):
        await respond(
            interaction, league, clan, public
        )

    @group.command(
        name="unbreakables",
        description="Find upcoming opponent defensive holds"
    )
    @app_commands.choices(clan=CHOICES)
    async def unbreakables_command(
        interaction: discord.Interaction,
        clan: str = HOME,
        public: bool = False
    ):
        await respond(
            interaction, unbreakables, clan, public
        )

    @group.command(
        name="late-watch",
        description="Identify historical late-attack tendencies"
    )
    @app_commands.choices(clan=CHOICES)
    async def late_watch_command(
        interaction: discord.Interaction,
        clan: str = HOME,
        public: bool = False
    ):
        await respond(
            interaction, late_watch, clan, public
        )
