import asyncio
import logging
import discord

import ai_commentary as ai

log = logging.getLogger("automatic_ai")

TEST_GUILD = "0"
TEST_CHANNEL = "0"


async def enhance(
    embed, war_id, war, kind, clan_tag,
    event, since_order, guild_id, channel_id
):

    try:

        if not ai.settings()["enabled"]:
            return embed, None

        if str(guild_id) != TEST_GUILD:
            return embed, None

        if str(channel_id) != TEST_CHANNEL:
            return embed, None

        if not (
            event in ("start", "end")
            or event.startswith("update-")
        ):
            return embed, None

        result, reason = await asyncio.wait_for(
            ai.generate(
                war_id,
                war,
                kind,
                clan_tag,
                purpose=f"automatic:{event}",
                since_order=since_order
            ),
            timeout=40
        )

        if not result:

            log.info(
                "Traditional fallback for %s: %s",
                event, reason
            )

            return embed, None

        embed.title = result["title"]

        embed.description = (
            f"**{kind} | BNSN Sports Commentary**"
            f"\n\n{result['text']}"
        )

        embed.set_footer(
            text="BASH NATION | AI-Assisted Sports Commentary"
        )

        return embed, result["id"]

    except Exception as exc:

        log.warning(
            "Automatic AI fallback: %s",
            type(exc).__name__
        )

        return embed, None


def published(row_id):

    if row_id is None:
        return

    try:

        with ai.connect() as db:

            db.execute("""
                UPDATE ai_generations
                SET published_at=?
                WHERE id=?
            """, (ai.now(), row_id))

    except Exception:
        log.exception(
            "Could not record AI publication timestamp"
        )
