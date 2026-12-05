import json
import logging
import sqlite3
from pathlib import Path
from datetime import datetime, timezone, timedelta

import discord
from discord.ext import tasks

DB = Path(__file__).resolve().parent / "data/clan.db"
log = logging.getLogger("replay_scout")


def now():
    return datetime.now(timezone.utc)


def connect():
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    return db


def initialize():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS replay_requests (
                guild_id TEXT NOT NULL,
                war_id TEXT NOT NULL,
                attack_order INTEGER NOT NULL,
                player_name TEXT NOT NULL,
                opponent_name TEXT NOT NULL,
                stars INTEGER NOT NULL,
                destruction REAL NOT NULL,
                reason TEXT NOT NULL,
                priority TEXT NOT NULL,
                requested_at TEXT NOT NULL,
                status TEXT NOT NULL,
                message_id TEXT,
                PRIMARY KEY (
                    guild_id, war_id, attack_order
                )
            )
        """)


def candidates(clan_tag):
    with connect() as db:
        rows = db.execute("""
            SELECT war_id, raw_json, updated_at
            FROM wars
            WHERE state='inWar'
            ORDER BY end_time ASC
        """).fetchall()

    for row in rows:
        war = json.loads(row["raw_json"])

        updated = datetime.fromisoformat(
            row["updated_at"]
        )

        if updated.tzinfo is None:
            updated = updated.replace(
                tzinfo=timezone.utc
            )

        if now() - updated > timedelta(minutes=15):
            continue

        own = war["clan"]
        enemy = war["opponent"]

        if own["tag"] != clan_tag:
            own, enemy = enemy, own

        if own["tag"] != clan_tag:
            continue

        members = {
            m["tag"]: m
            for team in (own, enemy)
            for m in team.get("members", [])
        }

        attacks = []

        for side, team in enumerate((own, enemy)):
            for member in team.get("members", []):
                for attack in member.get("attacks", []):
                    attacks.append(
                        (side, member, attack)
                    )

        attacks.sort(key=lambda x: x[2]["order"])

        if [a[2]["order"] for a in attacks] != list(
            range(1, len(attacks) + 1)
        ):
            continue

        scores = [0, 0]
        best = [{}, {}]
        found = []

        for side, attacker, attack in attacks:
            defender = members.get(
                attack["defenderTag"], {}
            )

            stars = attack["stars"]
            destruction = attack["destructionPercentage"]

            ath = attacker.get("townhallLevel", 0)
            dth = defender.get("townhallLevel", 0)

            target = attack["defenderTag"]
            previous = best[side].get(target, 0)

            gain = max(0, stars - previous)
            best[side][target] = max(previous, stars)

            before = scores.copy()
            scores[side] += gain

            reasons = []
            priority = 1

            if side == 0:

                if stars == 3 and ath and dth:

                    if dth - ath >= 2:
                        reasons.append(
                            "Perfect attack against a "
                            "Town Hall two or more levels higher"
                        )
                        priority = 3

                    elif dth > ath:
                        reasons.append(
                            "Perfect attack against a higher "
                            "Town Hall"
                        )
                        priority = 3

                if (
                    gain > 0
                    and before[0] <= before[1]
                    and scores[0] > scores[1]
                    and before[1] > 0
                ):
                    reasons.append(
                        "BashNation takes or reclaims the lead"
                    )
                    priority = max(priority, 3)

                if (
                    gain > 0
                    and before[0] < before[1]
                    and scores[0] == scores[1]
                ):
                    reasons.append(
                        "Battle-tying scoring contribution"
                    )
                    priority = max(priority, 2)

                if stars == 2 and destruction >= 95:
                    reasons.append(
                        "Near-perfect attack"
                    )
                    priority = max(priority, 2)

                if (
                    stars == 3
                    and gain == 3
                    and before[0] < before[1]
                ):
                    reasons.append(
                        "Three-star comeback contribution"
                    )
                    priority = max(priority, 2)

            else:

                if (
                    ath and dth
                    and ath >= dth
                    and (
                        stars <= 1
                        or (stars == 2 and destruction <= 70)
                    )
                ):
                    reasons.append(
                        "Exceptional defensive hold"
                    )
                    priority = 2

            if not reasons:
                continue

            player = attacker if side == 0 else defender
            opponent = defender if side == 0 else attacker

            found.append({
                "war_id": row["war_id"],
                "order": attack["order"],
                "player": player.get("name", "?"),
                "opponent": opponent.get("name", "?"),
                "stars": stars,
                "destruction": destruction,
                "reason": "; ".join(reasons),
                "priority": priority,
                "defense": side == 1,
                "attacker_th": ath,
                "defender_th": dth,
                "before": before,
                "after": scores.copy(),
                "enemy": enemy["name"]
            })

        if scores != [own["stars"], enemy["stars"]]:
            continue

        return sorted(
            found,
            key=lambda x: (
                -x["priority"], x["order"]
            )
        )

    return []


def reserve(guild_id, item):
    with connect() as db:
        result = db.execute("""
            INSERT OR IGNORE INTO replay_requests (
                guild_id, war_id, attack_order,
                player_name, opponent_name,
                stars, destruction, reason,
                priority, requested_at, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            str(guild_id),
            item["war_id"],
            item["order"],
            item["player"],
            item["opponent"],
            item["stars"],
            item["destruction"],
            item["reason"],
            str(item["priority"]),
            now().isoformat(),
            "sending"
        ))

        return result.rowcount == 1


def finish(guild_id, item, status, message_id=None):
    with connect() as db:
        db.execute("""
            UPDATE replay_requests
            SET status=?, message_id=?
            WHERE guild_id=?
            AND war_id=?
            AND attack_order=?
        """, (
            status,
            message_id,
            str(guild_id),
            item["war_id"],
            item["order"]
        ))


async def publish(bot, clan_tag):
    items = candidates(clan_tag)

    if not items:
        return

    with connect() as db:
        channels = db.execute("""
            SELECT l.guild_id,
                   l.channel_id AS live_channel,
                   r.channel_id AS replay_channel
            FROM live_channels l
            JOIN replay_channels r
            ON l.guild_id=r.guild_id
        """).fetchall()

    for config in channels:

        guild = bot.get_guild(int(config["guild_id"]))

        if not guild:
            continue

        channel = guild.get_channel(
            int(config["live_channel"])
        )

        replay = guild.get_channel(
            int(config["replay_channel"])
        )

        if not channel or not replay:
            continue

        permissions = channel.permissions_for(guild.me)

        if not (
            permissions.send_messages
            and permissions.embed_links
        ):
            continue

        sent = 0

        for item in items:

            if sent >= 4:
                break

            if not reserve(guild.id, item):
                continue

            player = item["player"]
            opponent = item["opponent"]

            embed = discord.Embed(
                title="🎥 BNSN REPLAY WANTED!",
                description=(
                    f"{player} vs {opponent}\n\n"
                    f"{item['reason']}!"
                ),
                color=0x39FF14,
                timestamp=now()
            )

            label = (
                "Defensive performance"
                if item["defense"]
                else "Attack performance"
            )

            embed.add_field(
                name=label,
                value=(
                    f"{item['stars']} stars | "
                    f"{item['destruction']}% destruction\n"
                    f"TH{item['attacker_th']} vs "
                    f"TH{item['defender_th']}"
                ),
                inline=False
            )

            before = item["before"]
            after = item["after"]

            embed.add_field(
                name="Battle impact",
                value=(
                    f"{before[0]}–{before[1]} → "
                    f"{after[0]}–{after[1]}\n"
                    f"BashNation vs {item['enemy']}"
                ),
                inline=False
            )

            embed.add_field(
                name="Calling our clan members!",
                value=(
                    "We would love to feature this moment "
                    "in an upcoming BNSN broadcast.\n\n"
                    f"Screen-record the replay and submit "
                    f"it in {replay.mention} using "
                    "`/replay upload`.\n\n"
                    "Please enable BNSN permission if "
                    "you agree to broadcast use."
                ),
                inline=False
            )

            embed.set_footer(
                text="Every attack tells a story."
            )

            try:
                message = await channel.send(
                    embed=embed,
                    allowed_mentions=(
                        discord.AllowedMentions.none()
                    )
                )

                finish(
                    guild.id,
                    item,
                    "sent",
                    str(message.id)
                )

                sent += 1

                log.info(
                    "Replay requested: %s, attack %s",
                    player, item["order"]
                )

            except Exception:
                finish(guild.id, item, "uncertain")
                log.exception(
                    "Replay request delivery failed"
                )


def register(bot, clan_tag):
    initialize()

    @tasks.loop(minutes=5)
    async def scout_loop():
        try:
            await publish(bot, clan_tag)
        except Exception:
            log.exception("Replay Scout cycle failed")

    @bot.listen("on_ready")
    async def start_replay_scout():
        if not scout_loop.is_running():
            scout_loop.start()

    log.info("BNSN Replay Scout registered")


if __name__ == "__main__":
    import sys
    from dotenv import dotenv_values

    if "--report" in sys.argv:

        print("===== BNSN REPLAY REQUEST DESK =====")

        with connect() as db:
            rows = db.execute("""
                SELECT player_name, opponent_name,
                       stars, destruction, reason,
                       priority, status, requested_at,
                       war_id, attack_order
                FROM replay_requests
                ORDER BY requested_at DESC
                LIMIT 100
            """).fetchall()

            for row in rows:
                print(*row, sep=" | ")

            if not rows:
                print("No recorded replay requests.")

        print("Replay submissions are tracked separately.")

    else:
        tag = dotenv_values(".env")["CLAN_TAG"]

        print("===== REPLAY SCOUT PREVIEW =====")

        items = candidates(tag)

        for item in items:
            print(
                item["player"],
                "|", item["stars"], "stars",
                "|", item["destruction"], "%",
                "|", item["reason"]
            )

        print("Potential replay requests:", len(items))
        print("Preview only. No messages sent.")
