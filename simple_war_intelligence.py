"""Accessible BNSN battlefield reporting."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import discord
import commentary
import live_feed
import battlefield_intelligence
import war_messages

EASTERN = ZoneInfo("America/New_York")


def safe(value):
    return live_feed.safe(value)


def analyze(war, kind, clan_tag):

    report = live_feed.analyze(
        war, kind, clan_tag
    )

    allowance = war.get(
        "attacksPerMember",
        1 if kind.upper() == "CWL" else 2
    )

    if (
        len(report["ours"]) != report["own"]["attacks"]
        or len(report["theirs"]) != report["enemy"]["attacks"]
    ):
        raise ValueError("Incomplete attack history")

    outlook = war_messages.tighten(
        battlefield_intelligence.outlook(
            report, allowance, war["state"]
        ),
        war, kind, clan_tag
    )

    return report, outlook, allowance


def build(war, kind, clan_tag, event="six-hour"):

    report, outlook, allowance = analyze(
        war, kind, clan_tag
    )

    own = report["own"]
    enemy = report["enemy"]

    ours = outlook["ours"]
    theirs = outlook["theirs"]

    final = war["state"] == "warEnded"

    score = (
        own["stars"],
        own["destructionPercentage"]
    )

    opposition = (
        enemy["stars"],
        enemy["destructionPercentage"]
    )

    lead = own["stars"] - enemy["stars"]

    if final:

        if score > opposition:
            title = "🎉 BASHNATION WINS!"
            narrative = "Congratulations on a hard-fought victory."
            color = 0x39FF14

        elif score < opposition:
            title = "🤝 WAR COMPLETE"
            narrative = (
                "The opposition takes the victory. "
                "Regroup and prepare for the next battle."
            )
            color = 0xEF4444

        else:
            title = "⚖️ WAR ENDS IN A DRAW"
            narrative = "Both teams finished level."
            color = 0xF59E0B

    elif outlook["clinched"] == "ours":

        title = "🏆 VICTORY SECURED!"
        narrative = (
            "Our opponent cannot overtake our star total "
            "with their remaining attacks."
        )
        color = 0x39FF14

    elif outlook["clinched"] == "theirs":

        title = "💪 FINISH STRONG"
        narrative = (
            "The opponent has secured victory on stars. "
            "Remaining attacks still matter for participation "
            "and CWL scoring."
        )
        color = 0xF59E0B

    elif outlook["clinched"] == "draw":

        title = "⚖️ HEADING FOR A DRAW"
        narrative = ""
        color = 0xF59E0B

    elif lead > 0:

        title = "⚔️ BASHNATION IS LEADING"
        narrative = (
            f"We are ahead by {lead} "
            f"{'star' if lead == 1 else 'stars'}. "
            "Keep the momentum going."
        )
        color = 0x39FF14

    elif lead < 0:

        title = "💪 TIME FOR A COMEBACK"
        narrative = (
            f"We trail by {-lead} "
            f"{'star' if lead == -1 else 'stars'}. "
            "Make every remaining attack count."
        )
        color = 0xF59E0B

    else:

        title = "🔥 THE BATTLE IS TIED"
        narrative = (
            "Both teams have equal stars. "
            "Destruction percentage breaks a star tie."
        )
        color = 0xF59E0B

    if not final and outlook.get("certain"):
        narrative = safe(outlook["certain"][1])
        if outlook["clinched"] == "theirs":
            narrative += " Remaining attacks still matter for participation."

    if not final:

        if event == "one-hour":
            title = "⏰ FINAL CALL — ONE HOUR OR LESS"
            color = 0xEF4444

        elif event == "six-hour":
            title = "⚔️ SIX-HOUR WAR BRIEFING"

        elif event == "start":
            title = "⚔️ BATTLE DAY HAS BEGUN!"

    embed = discord.Embed(
        title=title,
        description=(
            f"**{safe(own['name'])} vs "
            f"{safe(enemy['name'])}**\n"
            f"{safe(kind)} | "
            f"{'FINAL RESULT' if final else 'LIVE UPDATE'}"
        ),
        color=color,
        timestamp=datetime.now(timezone.utc)
    )

    def add(name, value, inline=False):

        if (
            len(value) <= 1024
            and len(embed.fields) < 25
            and len(embed) + len(name) + len(value) <= 5800
        ):
            embed.add_field(
                name=name,
                value=value,
                inline=inline
            )

    add(
        "🟢 Our team",
        f"**{own['stars']} ⭐**\n"
        f"{own['destructionPercentage']:.1f}% destruction\n"
        f"{len(report['ours'])}/"
        f"{allowance * len(own['members'])} attacks",
        True
    )

    add(
        "🔴 Opponent",
        f"**{enemy['stars']} ⭐**\n"
        f"{enemy['destructionPercentage']:.1f}% destruction\n"
        f"{len(report['theirs'])}/"
        f"{allowance * len(enemy['members'])} attacks",
        True
    )

    add("📊 What you need to know", narrative)

    remaining = []

    for member in own["members"]:

        unused = max(
            0,
            allowance - len(member.get("attacks", []))
        )

        if unused:
            remaining.append((
                member["name"], unused
            ))

    unused = sum(n for _, n in remaining)

    if final:

        if unused:
            add(
                "📋 Final participation",
                f"{unused} attacks went unused."
            )
        else:
            add(
                "✅ Perfect participation",
                "Everyone completed their required attacks."
            )

    else:

        add(
            "⚔️ Attacks remaining",
            f"**Our team: {ours['remaining']}**\n"
            f"Opponent: {theirs['remaining']}"
        )

    triples = sum(
        a["stars"] == 3 for a in report["ours"]
    )

    holds = sum(
        a["stars"] < 3 for a in report["theirs"]
    )

    add(
        "🌟 Battlefield highlights",
        f"Our team has earned {triples} triples"
        f"{war_messages.cleared_text(war, kind, clan_tag)}.\n"
        f"{holds} enemy attacks finished below three stars."
    )

    if not final:

        end = commentary.parse_time(war["endTime"])
        unix = int(end.timestamp())

        add(
            "⏰ War deadline",
            end.astimezone(EASTERN).strftime(
                "%A, %I:%M %p ET"
            )
            + f"\n<t:{unix}:R>"
            + f" • <t:{unix}:f>"
        )

        if remaining:

            names = []

            for name, count in remaining:

                line = f"• {safe(name)}"

                if count > 1:
                    line += f" ({count} attacks)"

                candidate = "\n".join(names + [line])

                if len(candidate) > 950:

                    add("Players needing to attack",
                        "\n".join(names))

                    names = []

                names.append(line)

            if names:

                add(
                    "Players needing to attack",
                    "\n".join(names)
                )

        else:

            add(
                "✅ All attacks completed",
                "Thank you for doing your part!"
            )

    elif remaining:

        names = [
            f"{safe(name)} ({count})"
            for name, count in remaining
        ]

        text = ", ".join(names)

        if len(text) <= 1000:
            add("Unused attacks by player", text)

    embed.set_footer(
        text="BNSN | Together we fight. Together we win."
    )

    return embed
