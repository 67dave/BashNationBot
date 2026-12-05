"""Discord administration for BashNation giveaways."""

import asyncio
import sqlite3

from urllib.parse import quote
from datetime import datetime
from contextlib import closing

import discord
from discord import app_commands

import giveaway_events as events
import giveaway_drawing as drawing
import giveaway_dashboard as dashboard
import giveaway_eligibility as eligibility
import live_feed

GREEN = 0x39FF14


def safe(value):
    return live_feed.safe(value)


def event_embed(event):

    embed = discord.Embed(
        title=f"🎁 {safe(event['name'])}"[:256],
        description=(
            f"**Prize:** {safe(event['prize'])}\n"
            f"Eligibility month: {event['month']}\n"
            f"Event ID: {event['id']}"
        ),
        color=GREEN
    )

    embed.add_field(
        name="Status",
        value=event["status"]
    )

    embed.add_field(
        name="Rules confirmed",
        value=(
            "Yes" if event["rules_confirmed"]
            else "No"
        )
    )

    embed.add_field(
        name="Claim period",
        value=f"{event['claim_hours']} hours"
    )

    rules = event["rules"]

    embed.add_field(
        name="Qualification requirements",
        value="\n".join(
            f"{misses} missed wars: "
            f"{required} total wars"
            for misses, required in
            rules["required_wars"].items()
        ) + (
            f"\nMinimum regular wars: "
            f"{rules['minimum_regular']}"
        ),
        inline=False
    )

    if event["draw_at"]:

        unix = int(datetime.fromisoformat(
            event["draw_at"]
        ).timestamp())

        embed.add_field(
            name="Scheduled drawing",
            value=f"<t:{unix}:F>\n<t:{unix}:R>",
            inline=False
        )

    embed.set_footer(
        text="BashNation Giveaway Center"
    )

    return embed


def winner_embed(event, result):

    deadline = int(datetime.fromisoformat(
        result["claim_deadline"]
    ).timestamp())

    embed = discord.Embed(
        title="🎉 BASHNATION GIVEAWAY WINNER!",
        description=(
            f"**{safe(event['name'])}**\n\n"
            f"Congratulations, "
            f"**{safe(result['winner_name'])}**!"
        ),
        color=GREEN
    )

    embed.add_field(
        name="🏆 Winner",
        value=(
            f"{safe(result['winner_name'])}\n"
            f"{result['winner_tag']}"
        ),
        inline=False
    )

    embed.add_field(
        name="🎁 Prize",
        value=safe(event["prize"])[:1000],
        inline=False
    )

    embed.add_field(
        name="Eligible drawing pool",
        value=str(result["pool_size"])
    )

    embed.add_field(
        name="Chance of winning",
        value=f"{100/result['pool_size']:.2f}%"
    )

    embed.add_field(
        name="Claim deadline",
        value=f"<t:{deadline}:F>\n<t:{deadline}:R>",
        inline=False
    )

    embed.set_footer(
        text=(
            f"Event #{event['id']} | "
            f"Drawing #{result['draw_number']} | "
            "Secure random selection"
        )
    )

    return embed


def register(group, coc_get, clan_tag):

    events.initialize()

    async def membership():

        data = await coc_get(
            f"clans/{quote(clan_tag, safe='')}/members"
        )

        members = data.get("items", [])

        if not members:
            raise ValueError(
                "Fresh clan membership unavailable."
            )

        return {
            member["tag"]
            for member in members
        }

    async def error(interaction, exc):

        if isinstance(exc, ValueError):
            message = str(exc)

        elif isinstance(exc, sqlite3.IntegrityError):
            message = (
                "Duplicate event or database "
                "constraint encountered."
            )

        else:
            message = (
                "Operation could not be completed. "
                "Check the event status before retrying."
            )

        if interaction.response.is_done():

            await interaction.followup.send(
                message, ephemeral=True
            )

        else:

            await interaction.response.send_message(
                message, ephemeral=True
            )

    @group.command(
        name="create",
        description="Create a qualification-based giveaway"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def create(
        interaction: discord.Interaction,
        name: str,
        month: str,
        prize: str
    ):

        await interaction.response.defer(ephemeral=True)

        try:

            event_id = await asyncio.to_thread(
                events.create,
                interaction.guild_id,
                name, month, prize,
                interaction.user.id
            )

            event = events.get(
                interaction.guild_id, event_id
            )

            await interaction.followup.send(
                embed=event_embed(event),
                ephemeral=True,
                allowed_mentions=(
                    discord.AllowedMentions.none()
                )
            )

        except Exception as exc:
            await error(interaction, exc)

    @group.command(
        name="events",
        description="List named giveaways"
    )
    async def list_events(
        interaction: discord.Interaction
    ):

        rows = events.events(
            interaction.guild_id
        )

        embed = discord.Embed(
            title="🎁 BashNation Giveaway Events",
            color=GREEN
        )

        for row in rows[:15]:

            embed.add_field(
                name=(
                    f"#{row['id']} | "
                    f"{safe(row['name'])}"
                )[:256],
                value=(
                    f"{row['month']} | "
                    f"{row['status']}\n"
                    f"Prize: {safe(row['prize'])}"
                )[:1000],
                inline=False
            )

        if not rows:
            embed.description = "No named giveaways."

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True,
            allowed_mentions=(
                discord.AllowedMentions.none()
            )
        )

    @group.command(
        name="event",
        description="Inspect a named giveaway"
    )
    async def event_details(
        interaction: discord.Interaction,
        event_id: int
    ):

        try:

            event = events.get(
                interaction.guild_id, event_id
            )

            await interaction.response.send_message(
                embed=event_embed(event),
                ephemeral=True,
                allowed_mentions=(
                    discord.AllowedMentions.none()
                )
            )

        except Exception as exc:
            await error(interaction, exc)

    @group.command(
        name="rules",
        description="Configure rules for an open giveaway"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def rules(
        interaction: discord.Interaction,
        event_id: int,
        minimum_regular: int,
        requirements: str
    ):

        try:

            values = [
                int(value.strip())
                for value in requirements.split(",")
            ]

            configured = {
                "minimum_regular": minimum_regular,
                "miss_mode": "wars",
                "required_wars": {
                    str(index): value
                    for index, value in enumerate(values)
                }
            }

            events.update_rules(
                interaction.guild_id,
                event_id,
                configured,
                interaction.user.id
            )

            event = events.get(
                interaction.guild_id, event_id
            )

            await interaction.response.send_message(
                embed=event_embed(event),
                ephemeral=True
            )

        except Exception as exc:
            await error(interaction, exc)

    @group.command(
        name="confirm-rules",
        description="Approve an event's final eligibility rules"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def confirm_rules(
        interaction: discord.Interaction,
        event_id: int,
        confirm: bool
    ):

        try:

            if not confirm:
                raise ValueError("Confirmation required.")

            drawing.confirm_rules(
                interaction.guild_id,
                event_id,
                interaction.user.id
            )

            await interaction.response.send_message(
                "Giveaway rules confirmed.",
                ephemeral=True
            )

        except Exception as exc:
            await error(interaction, exc)

    @group.command(
        name="review",
        description="Review an open event's eligibility"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def review(
        interaction: discord.Interaction,
        event_id: int
    ):

        await interaction.response.defer(ephemeral=True)

        try:

            event = events.get(
                interaction.guild_id, event_id
            )

            if event["status"] != "OPEN":
                raise ValueError(
                    "Live review is for open events only."
                )

            data = await asyncio.to_thread(
                events.preview,
                interaction.guild_id,
                event_id
            )

            embed = dashboard.status_embed(data)

            embed.title = (
                f"🎁 {safe(event['name'])} | Review"
            )[:256]

            await interaction.followup.send(
                embed=embed,
                ephemeral=True,
                allowed_mentions=(
                    discord.AllowedMentions.none()
                )
            )

        except Exception as exc:
            await error(interaction, exc)

    @group.command(
        name="freeze",
        description="Lock the final eligible participant pool"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def freeze(
        interaction: discord.Interaction,
        event_id: int,
        coverage_confirmed: bool
    ):

        await interaction.response.defer(ephemeral=True)

        try:

            members = await membership()

            result = await asyncio.to_thread(
                drawing.freeze,
                interaction.guild_id,
                event_id,
                interaction.user.id,
                members,
                coverage_confirmed
            )

            await interaction.followup.send(
                f"Eligibility frozen.\n"
                f"Eligible accounts: "
                f"{result['eligible_count']}\n"
                f"Pool SHA-256:\n"
                f"`{result['pool_sha256']}`",
                ephemeral=True
            )

        except Exception as exc:
            await error(interaction, exc)

    @group.command(
        name="draw",
        description="Select the winner of a frozen giveaway"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def draw(
        interaction: discord.Interaction,
        event_id: int,
        confirm: bool
    ):

        await interaction.response.defer(ephemeral=True)

        try:

            if not confirm:
                raise ValueError("Confirmation required.")

            event = events.get(
                interaction.guild_id, event_id
            )

            if event["status"] != "FROZEN":
                raise ValueError(
                    "Use a frozen event for the first draw."
                )

            members = await membership()

            result = await asyncio.to_thread(
                drawing.draw,
                interaction.guild_id,
                event_id,
                interaction.user.id,
                members
            )

            await interaction.followup.send(
                embed=winner_embed(event, result),
                ephemeral=True,
                allowed_mentions=(
                    discord.AllowedMentions.none()
                )
            )

        except Exception as exc:
            await error(interaction, exc)

    @group.command(
        name="redraw",
        description="Redraw after an expired prize claim"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def redraw(
        interaction: discord.Interaction,
        event_id: int,
        confirm: bool
    ):

        await interaction.response.defer(ephemeral=True)

        try:

            if not confirm:
                raise ValueError("Confirmation required.")

            event = events.get(
                interaction.guild_id, event_id
            )

            if event["status"] != "DRAWN":
                raise ValueError(
                    "No existing drawing to replace."
                )

            members = await membership()

            result = await asyncio.to_thread(
                drawing.draw,
                interaction.guild_id,
                event_id,
                interaction.user.id,
                members
            )

            await interaction.followup.send(
                embed=winner_embed(event, result),
                ephemeral=True,
                allowed_mentions=(
                    discord.AllowedMentions.none()
                )
            )

        except Exception as exc:
            await error(interaction, exc)

    @group.command(
        name="verify-claim",
        description="Record an administrator-verified prize claim"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def verify_claim(
        interaction: discord.Interaction,
        event_id: int,
        player_tag: str
    ):

        try:

            tag = "#" + player_tag.strip().upper().lstrip("#")

            drawing.claim(
                interaction.guild_id,
                event_id,
                tag,
                interaction.user.id
            )

            await interaction.response.send_message(
                "Prize claim verified and recorded.",
                ephemeral=True
            )

        except Exception as exc:
            await error(interaction, exc)

    @group.command(
        name="complete",
        description="Finalize a claimed giveaway"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def complete(
        interaction: discord.Interaction,
        event_id: int
    ):

        try:

            drawing.complete(
                interaction.guild_id,
                event_id,
                interaction.user.id
            )

            await interaction.response.send_message(
                "Giveaway completed and archived.",
                ephemeral=True
            )

        except Exception as exc:
            await error(interaction, exc)

    @group.command(
        name="cancel",
        description="Cancel an open giveaway"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def cancel(
        interaction: discord.Interaction,
        event_id: int,
        confirm: bool
    ):

        try:

            if not confirm:
                raise ValueError("Confirmation required.")

            events.cancel(
                interaction.guild_id,
                event_id,
                interaction.user.id
            )

            await interaction.response.send_message(
                "Giveaway cancelled.",
                ephemeral=True
            )

        except Exception as exc:
            await error(interaction, exc)
