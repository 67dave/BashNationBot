import random
import sqlite3
import logging
from datetime import datetime, timezone

import discord
import bot_store
import tracking
import newsroom

log = logging.getLogger("commentary")
GREEN = 0x39FF14


def initialize():
    with bot_store.connect(core=True) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS commentary_channels (
                guild_id TEXT PRIMARY KEY,
                channel_id TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS commentary_events (
                guild_id TEXT,
                war_id TEXT,
                event TEXT,
                sent_at TEXT,
                PRIMARY KEY (guild_id, war_id, event)
            );

            CREATE TABLE IF NOT EXISTS commentary_progress (
                guild_id TEXT,
                war_id TEXT,
                last_order INTEGER,
                last_post TEXT,
                post_count INTEGER,
                PRIMARY KEY (guild_id, war_id)
            );
        """)


def current_war(clan_tag):
    import json

    with tracking.connect() as db:
        rows = db.execute("""
            SELECT war_id, raw_json, war_type
            FROM wars
            WHERE state IN ('inWar', 'preparation')
            ORDER BY end_time ASC
        """).fetchall()

    for war_id, raw, kind in rows:
        war = json.loads(raw)
        if parse_time(war["endTime"]) > datetime.now(timezone.utc):
            return war_id, war, kind

    return None


def parse_time(value):
    return datetime.strptime(
        value, "%Y%m%dT%H%M%S.%fZ"
    ).replace(tzinfo=timezone.utc)


def sides(war, clan_tag):
    clan = war["clan"]
    enemy = war["opponent"]

    if clan["tag"] != clan_tag:
        clan, enemy = enemy, clan

    return clan, enemy


def attacks(side):
    return [
        attack
        for member in side.get("members", [])
        for attack in member.get("attacks", [])
    ]


def build_message(war, kind, clan_tag, event="update",
                  since_order=0):

    clan, enemy = sides(war, clan_tag)

    ours = attacks(clan)
    theirs = attacks(enemy)

    allowed = war.get(
        "attacksPerMember", 1 if kind == "CWL" else 2
    )

    remaining = []

    for member in clan.get("members", []):
        unused = allowed - len(member.get("attacks", []))
        if unused > 0:
            remaining.append((member["name"], unused))

    unused_total = sum(n for _, n in remaining)
    our_score = clan.get("stars", 0)
    their_score = enemy.get("stars", 0)
    triples = sum(a["stars"] == 3 for a in ours)

    minutes = max(0, int(
        (parse_time(war["endTime"]) -
         datetime.now(timezone.utc)).total_seconds() / 60
    ))

    hours, mins = divmod(minutes, 60)

    recent_ours = [
        a for a in ours if a.get("order", 0) > since_order
    ]
    recent_theirs = [
        a for a in theirs if a.get("order", 0) > since_order
    ]

    if event == "six-hour":
        title = random.choice([
            "Six-hour battle briefing!",
            "The final stretch is approaching!",
            "Six hours left on the battlefield!"
        ])
    elif event == "one-hour":
        title = random.choice([
            "Final call for attacks!",
            "One hour remaining!",
            "Time is running out!"
        ])
    elif event == "start" and hours < 23:
        title = "Battle day is underway!"
    elif event == "start":
        title = random.choice([
            "LET THE BATTLE BEGIN!",
            "The battlefield awaits!",
            "It's war time, Bash Nation!"
        ])
    elif event == "end":
        our_d = clan.get("destructionPercentage", 0)
        their_d = enemy.get("destructionPercentage", 0)

        if (our_score, our_d) > (their_score, their_d):
            title = "VICTORY FOR BASH NATION!"
        elif (our_score, our_d) < (their_score, their_d):
            title = "Battle complete — onward to the next!"
        else:
            title = "An evenly matched battle!"
    elif war["state"] == "preparation":
        title = "Preparing for battle!"
    elif our_score > their_score:
        title = random.choice([
            "Bash Nation holds the lead!",
            "Keeping the pressure on!",
            "Looking good on the battlefield!"
        ])
    elif our_score < their_score:
        title = random.choice([
            "Time to fight back!",
            "The opposition has the advantage!",
            "Looking for a comeback!"
        ])
    else:
        title = random.choice([
            "We've got ourselves a battle!",
            "It's neck and neck!",
            "Neither side is giving an inch!"
        ])

    lines = [f"**{kind} | {clan['name']} vs {enemy['name']}**"]

    if war["state"] == "preparation":
        lines.append("The teams are preparing for battle.")
    else:
        if recent_ours:
            new_triples = sum(
                a["stars"] == 3 for a in recent_ours
            )
            lines.append(
                f"Our team has delivered {len(recent_ours)} "
                f"{'attack' if len(recent_ours) == 1 else 'attacks'} in this update, including " 
                f"{new_triples} {'triple' if new_triples == 1 else 'triples'}."
            )

        if recent_theirs:
            defended = sum(
                a["stars"] < 3 for a in recent_theirs
            )
            lines.append(
                f"Of {len(recent_theirs)} enemy {'attack' if len(recent_theirs) == 1 else 'attacks'}, "
                f"{defended} {'was' if defended == 1 else 'were'} held below three stars."
            )

        if not unused_total:
            lines.append(
                "Every Bash Nation attack has been used!"
            )
        elif event in ("six-hour", "one-hour"):
            lines.append(random.choice([
                "Let's finish strong!",
                "Make every remaining attack count!",
                "Don't leave those attacks on the table!"
            ]))

    embed = discord.Embed(
        title=title,
        description="\n\n".join(lines),
        color=GREEN
    )

    embed.add_field(
        name=clan["name"],
        value=f"{our_score} stars"
    )
    embed.add_field(
        name=enemy["name"],
        value=f"{their_score} stars"
    )
    embed.add_field(
        name="Perfect attacks",
        value=str(triples)
    )
    embed.add_field(
        name="Attacks used",
        value=f"{len(ours)}/{len(ours)+unused_total}"
    )
    if event != "end":
        embed.add_field(
            name="Time until war ends",
            value=f"{hours}h {mins}m"
        )

    if remaining and event in ("six-hour", "one-hour", "end"):
        text = "\n".join(
            f"{safe_display_name(name)} — {n}"
            for name, n in remaining
        )
        embed.add_field(
            name=("Unused attacks" if event == "end"
                  else "Still to attack"),
            value=text[:1000],
            inline=False
        )

    embed.set_footer(text="BASH NATION | War Commentary")
    embed.timestamp = datetime.now(timezone.utc)

    import contextual_reporting

    return contextual_reporting.build(
        embed, war, kind, clan_tag,
        event, since_order, detailed=True
    )


def configure(guild_id, channel_id):
    with bot_store.connect(core=True) as db:
        db.execute("""
            INSERT OR REPLACE INTO commentary_channels
            VALUES (?, ?)
        """, (str(guild_id), str(channel_id)))


def disable(guild_id):
    with bot_store.connect(core=True) as db:
        db.execute("""
            DELETE FROM commentary_channels
            WHERE guild_id = ?
        """, (str(guild_id),))


async def publish(bot, clan_tag):
    import json

    now = datetime.now(timezone.utc)

    with bot_store.connect(core=True) as db:
        channels = db.execute("""
            SELECT guild_id, channel_id
            FROM commentary_channels
        """).fetchall()

        rows = db.execute("""
            SELECT war_id, raw_json, war_type, updated_at
            FROM core.wars
            WHERE state IN ('inWar', 'warEnded')
        """).fetchall()

    for war_id, raw, kind, updated in rows:
        war = json.loads(raw)

        if (now - datetime.fromisoformat(updated)
                ).total_seconds() > 900:
            continue

        clan, enemy = sides(war, clan_tag)
        newsroom.scan(war_id, war, kind, clan_tag)

        all_attacks = attacks(clan) + attacks(enemy)
        max_order = max(
            (a.get("order", 0) for a in all_attacks),
            default=0
        )

        end = parse_time(war["endTime"])
        hours_left = (end - now).total_seconds() / 3600

        allowed = war.get(
            "attacksPerMember", 1 if kind == "CWL" else 2
        )
        unused = sum(
            max(0, allowed - len(m.get("attacks", [])))
            for m in clan.get("members", [])
        )

        for guild_id, channel_id in channels:
            channel = bot.get_channel(int(channel_id))
            if channel is None:
                try:
                    channel = await bot.fetch_channel(int(channel_id))
                except discord.HTTPException as exc:
                    log.warning("Channel lookup failed for %s: %s", channel_id, exc)
                    continue
            if str(getattr(getattr(channel, 'guild', None), 'id', '')) != str(guild_id):
                log.warning("Channel guild mismatch: %s", channel_id)
                continue
            if channel is None:
                continue

            with bot_store.connect(core=True) as db:
                sent = {
                    row[0] for row in db.execute("""
                        SELECT event FROM commentary_events
                        WHERE guild_id=? AND war_id=?
                    """, (guild_id, war_id))
                }

                progress = db.execute("""
                    SELECT last_order, last_post, post_count
                    FROM commentary_progress
                    WHERE guild_id=? AND war_id=?
                """, (guild_id, war_id)).fetchone()

            last_order, last_post, count = (
                progress or (0, None, 0)
            )

            event = None

            if war["state"] == "warEnded":
                if -2 <= hours_left <= 0 and "end" not in sent:
                    event = "end"

            elif hours_left > 0:
                if hours_left <= 1:
                    if unused and "one-hour" not in sent:
                        event = "one-hour"

                elif hours_left <= 6:
                    if "six-hour" not in sent:
                        event = "six-hour"

                elif "start" not in sent and hours_left > 6:
                    event = "start"

                if event is None and count < 6:
                    elapsed = (
                        (now - datetime.fromisoformat(last_post)
                         ).total_seconds()
                        if last_post else 3600
                    )
                    new_count = sum(
                        a.get("order", 0) > last_order
                        for a in all_attacks
                    )
                    if new_count >= 4 and elapsed >= 3600:
                        event = f"update-{count+1}"

            if event is None or event in sent:
                continue

            try:
                import automatic_ai

                embed = build_message(
                    war, kind, clan_tag,
                    event, last_order
                )

                embed, generation_id = await automatic_ai.enhance(
                    embed, war_id, war, kind, clan_tag,
                    event, last_order, guild_id, channel_id
                )

                await channel.send(
                    embed=embed,
                    allowed_mentions=discord.AllowedMentions.none()
                )
            except discord.HTTPException as exc:
                log.warning("Commentary delivery failed: %s", exc)
                continue

            with bot_store.connect(core=True) as db:
                db.execute("""
                    INSERT OR IGNORE INTO commentary_events
                    VALUES (?, ?, ?, ?)
                """, (guild_id, war_id, event, now.isoformat()))

                db.execute("""
                    INSERT OR REPLACE INTO commentary_progress
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    guild_id, war_id, max_order, now.isoformat(),
                    count + int(event.startswith("update-"))
                ))

            automatic_ai.published(generation_id)

            log.info("Published %s for war %s", event, war_id)



def safe_display_name(value):
    text = str(value)
    text = text.replace("\r", " ").replace("\n", " ")
    text = discord.utils.escape_markdown(text)
    text = text.replace("\\#", "#")
    return discord.utils.escape_mentions(text)
