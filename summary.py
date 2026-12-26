import json
import logging
import random
from datetime import datetime, timezone

import discord
import bot_store
import commentary

log = logging.getLogger("summary")


def initialize():
    with bot_store.connect(core=True) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS summary_channels (
                guild_id TEXT PRIMARY KEY,
                channel_id TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS summary_events (
                guild_id TEXT NOT NULL,
                war_id TEXT NOT NULL,
                event TEXT NOT NULL,
                sent_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, war_id, event)
            );
        """)


def configure(guild_id, channel_id):
    with bot_store.connect(core=True) as db:
        db.execute("""
            INSERT OR REPLACE INTO summary_channels
            VALUES (?, ?)
        """, (str(guild_id), str(channel_id)))


def disable(guild_id):
    with bot_store.connect(core=True) as db:
        db.execute("""
            DELETE FROM summary_channels
            WHERE guild_id = ?
        """, (str(guild_id),))


def configured_channel(guild_id):
    with bot_store.connect(core=True) as db:
        row = db.execute("""
            SELECT channel_id FROM summary_channels
            WHERE guild_id = ?
        """, (str(guild_id),)).fetchone()

    return row[0] if row else None


def remaining_attacks(war, kind, clan_tag):
    clan, enemy = commentary.sides(war, clan_tag)

    allowed = war.get(
        "attacksPerMember",
        1 if kind == "CWL" else 2
    )

    remaining = []

    for member in clan.get("members", []):
        unused = max(
            0, allowed - len(member.get("attacks", []))
        )

        if unused:
            remaining.append((member["name"], unused))

    return remaining


def build_message(war, kind, clan_tag, event="six-hour"):
    clan, enemy = commentary.sides(war, clan_tag)

    ours = commentary.attacks(clan)
    theirs = commentary.attacks(enemy)

    remaining = remaining_attacks(war, kind, clan_tag)

    unused = sum(n for _, n in remaining)

    our_score = clan.get("stars", 0)
    their_score = enemy.get("stars", 0)

    triples = sum(a["stars"] == 3 for a in ours)
    defended = sum(a["stars"] < 3 for a in theirs)

    seconds = max(
        0,
        (commentary.parse_time(war["endTime"]) -
         datetime.now(timezone.utc)).total_seconds()
    )

    hours, minutes = divmod(int(seconds / 60), 60)

    urgent = event == "one-hour"

    if urgent:
        title = random.choice([
            "FINAL CALL - ONE HOUR LEFT!",
            "Last chance to attack!",
            "The final hour is here!"
        ])
    else:
        title = random.choice([
            "Six-hour war briefing",
            "Six hours left on the battlefield!",
            "Bash Nation - Attack reminder"
        ])

    if our_score > their_score:
        narrative = random.choice([
            "Bash Nation holds the lead.",
            "We're ahead on stars. Let's keep it going!",
            "Our warriors have the advantage on stars."
        ])
    elif our_score < their_score:
        narrative = random.choice([
            "The opposition is ahead on stars.",
            "We're trailing on stars, but keep fighting!",
            "Let's make every remaining attack count."
        ])
    else:
        narrative = random.choice([
            "The teams are tied on stars!",
            "It's a close battle on the scoreboard.",
            "Neither side has a lead on stars."
        ])

    embed = discord.Embed(
        title=title,
        color=0xEF4444 if urgent else 0x39FF14
    )

    if remaining:
        names = [
            f"- {safe_display_name(name)}"
            + (f" ({n} attacks)" if n > 1 else "")
            for name, n in remaining
        ]

        chunks = []
        chunk = ""

        for name in names:
            if len(chunk) + len(name) + 1 > 1000:
                chunks.append(chunk)
                chunk = ""
            chunk += name + "\n"

        if chunk:
            chunks.append(chunk)

        for index, text in enumerate(chunks):
            embed.add_field(
                name=(
                    "Players still needing to attack"
                    if index == 0 else "Remaining players"
                ),
                value=text,
                inline=False
            )
    else:
        embed.add_field(
            name="Perfect participation!",
            value="Everyone has used their attacks.",
            inline=False
        )

    embed.add_field(
        name="Battle summary",
        value=(
            f"**{kind} | {clan['name']} vs {enemy['name']}**"
            f"\n\n{narrative}"
            f"\n\nOur team has delivered {triples} {'triple' if triples == 1 else 'triples'}. "
            f"We've held {defended} enemy {'attack' if defended == 1 else 'attacks'} "
            "below three stars."
        ),
        inline=False
    )

    embed.add_field(
        name=clan["name"],
        value=f"{our_score} stars",
        inline=True
    )

    embed.add_field(
        name=enemy["name"],
        value=f"{their_score} stars",
        inline=True
    )

    embed.add_field(
        name="Attacks used",
        value=f"{len(ours)}/{len(ours) + unused}",
        inline=True
    )

    embed.add_field(
        name="Time remaining",
        value=f"{hours}h {minutes}m",
        inline=True
    )

    embed.add_field(
        name="Destruction",
        value=(
            f"Us: {clan.get('destructionPercentage', 0):.1f}%"
            f"\nThem: "
            f"{enemy.get('destructionPercentage', 0):.1f}%"
        ),
        inline=True
    )

    embed.set_footer(
        text="BASH NATION | Important War Reminder"
    )

    embed.timestamp = datetime.now(timezone.utc)

    return embed



async def publish(bot, clan_tag):

    import simple_war_intelligence as intelligence

    now = datetime.now(timezone.utc)

    with bot_store.connect(core=True) as db:

        channels = db.execute("""
            SELECT guild_id, channel_id
            FROM summary_channels
        """).fetchall()

        rows = db.execute("""
            SELECT war_id, raw_json,
                   war_type, updated_at
            FROM core.wars
            WHERE state IN ('inWar', 'warEnded')
        """).fetchall()

    if not channels:
        return

    for war_id, raw, kind, updated in rows:

        try:

            age = (
                now - datetime.fromisoformat(updated)
            ).total_seconds()

            if not 0 <= age <= 900:
                continue

            war = json.loads(raw)

            own, enemy = commentary.sides(
                war, clan_tag
            )

            if own.get("tag") != clan_tag:
                continue

            deadline = commentary.parse_time(
                war["endTime"]
            )

            began = commentary.parse_time(
                war["startTime"]
            )

            left = (
                deadline - now
            ).total_seconds()

            report, outlook, allowance = (
                intelligence.analyze(
                    war, kind, clan_tag
                )
            )

            events = []

            if war["state"] == "warEnded":

                final_age = (
                    now - deadline
                ).total_seconds()

                if 0 <= final_age <= 1800:
                    events.append("end")

            elif war["state"] == "inWar":

                if left <= 0:
                    continue

                elapsed = (
                    now - began
                ).total_seconds()

                if 0 <= elapsed <= 900:
                    events.append("start")

                if outlook["clinched"] == "ours":
                    events.append("clinched")

                if left <= 3600:

                    if outlook["ours"]["remaining"]:
                        events.append("one-hour")

                elif left <= 21600:

                    events.append("six-hour")

            for guild_id, channel_id in channels:

                for event in events:

                    with bot_store.connect(core=True) as db:

                        sent = db.execute("""
                            SELECT 1
                            FROM summary_events
                            WHERE guild_id=?
                              AND war_id=?
                              AND event=?
                        """, (
                            guild_id, war_id, event
                        )).fetchone()

                    if sent:
                        continue

                    channel = bot.get_channel(
                        int(channel_id)
                    )

                    if channel is None:

                        try:
                            channel = await bot.fetch_channel(
                                int(channel_id)
                            )

                        except discord.HTTPException:
                            continue

                    if not isinstance(
                        channel, discord.TextChannel
                    ):
                        continue

                    if str(channel.guild.id) != str(guild_id):
                        continue

                    embed = intelligence.build(
                        war, kind, clan_tag, event
                    )

                    try:

                        await channel.send(
                            embed=embed,
                            allowed_mentions=(
                                discord.AllowedMentions.none()
                            )
                        )

                    except discord.HTTPException as exc:

                        log.warning(
                            "Summary delivery failed: %s",
                            exc
                        )

                        continue

                    with bot_store.connect(core=True) as db:

                        db.execute("""
                            INSERT OR IGNORE
                            INTO summary_events
                            VALUES (?, ?, ?, ?)
                        """, (
                            guild_id,
                            war_id,
                            event,
                            now.isoformat()
                        ))

                    log.info(
                        "Published %s summary for war %s",
                        event,
                        war_id
                    )

                    # At most one new message per war
                    # and guild during this monitoring cycle.
                    break

        except Exception:

            log.exception(
                "Simplified war processing failed: %s",
                war_id
            )




def safe_display_name(value):
    text = str(value)
    text = text.replace("\r", " ").replace("\n", " ")
    text = discord.utils.escape_markdown(text)
    text = text.replace("\\#", "#")
    return discord.utils.escape_mentions(text)


# BNSN v0.15Q preview bridge
def build_message(war, kind, clan_tag, event="six-hour"):

    import simple_war_intelligence

    return simple_war_intelligence.build(
        war, kind, clan_tag, event
    )
