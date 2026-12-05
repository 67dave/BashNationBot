"""Discord controls for automatic giveaways."""

from contextlib import closing

import discord
from discord import app_commands

import giveaway_events as events
import giveaway_automation as automation
import giveaway_autorun as autorun
import giveaway_admin as admin


def register(group):

    automation.initialize()

    @group.command(
        name="automatic",
        description="Enable or pause automatic giveaway execution"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def automatic(
        interaction: discord.Interaction,
        event_id: int,
        enabled: bool
    ):

        guild = interaction.guild_id
        actor = interaction.user.id

        try:

            event = events.get(guild, event_id)

            if enabled:

                autorun.enable(
                    guild, event_id, actor
                )

                message = (
                    "Automatic giveaway enabled.\n"
                    "No manual drawing date is required.\n"
                    "The countdown begins after the "
                    "qualification period closes and "
                    "eligibility is verified."
                )

            else:

                with closing(events.connect()) as db, db:

                    db.execute("""
                        UPDATE giveaway_automation
                        SET enabled=0
                        WHERE event_id=?
                    """, (event_id,))

                    events.audit(
                        db, event_id,
                        "AUTOMATION PAUSED",
                        actor, {}
                    )

                message = (
                    "Automatic giveaway paused. "
                    "Existing records are preserved."
                )

        except ValueError as exc:

            message = str(exc)

        await interaction.response.send_message(
            message, ephemeral=True
        )

    @group.command(
        name="approve-coverage",
        description="Confirm that historical war coverage is complete"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def approve_coverage(
        interaction: discord.Interaction,
        event_id: int,
        confirmed: bool
    ):

        try:

            event = events.get(
                interaction.guild_id,
                event_id
            )

            if event["status"] != "OPEN":

                raise ValueError(
                    "Coverage approval is for open events."
                )

            with closing(events.connect()) as db, db:

                result = db.execute("""
                    UPDATE giveaway_automation
                    SET coverage_confirmed=?
                    WHERE event_id=?
                """, (
                    int(confirmed),
                    event_id
                ))

                if result.rowcount != 1:

                    raise ValueError(
                        "Enable automatic giveaway first."
                    )

                events.audit(
                    db, event_id,
                    "COVERAGE REVIEW",
                    interaction.user.id,
                    {"confirmed": confirmed}
                )

            message = (
                "Historical coverage approved."
                if confirmed else
                "Historical coverage approval withdrawn."
            )

        except ValueError as exc:

            message = str(exc)

        await interaction.response.send_message(
            message, ephemeral=True
        )

    @group.command(
        name="automation-status",
        description="Inspect automatic giveaway monitoring"
    )
    async def automation_status(
        interaction: discord.Interaction,
        event_id: int
    ):

        try:

            event = events.get(
                interaction.guild_id,
                event_id
            )

            embed = admin.event_embed(event)

            with closing(events.connect()) as db:

                row = db.execute("""
                    SELECT *
                    FROM giveaway_automation
                    WHERE event_id=?
                """, (event_id,)).fetchone()

            if row:

                embed.add_field(
                    name="Automatic execution",
                    value=(
                        "Enabled" if row["enabled"]
                        else "Paused"
                    )
                )

                embed.add_field(
                    name="Countdown",
                    value=(
                        f"{row['countdown_minutes']} minutes"
                    )
                )

                embed.add_field(
                    name="Coverage approved",
                    value=(
                        "Yes"
                        if row["coverage_confirmed"]
                        else "No"
                    )
                )

                embed.add_field(
                    name="Latest automation status",
                    value=(
                        row["last_reason"]
                        or "Awaiting first monitoring cycle."
                    )[:1000],
                    inline=False
                )

            else:

                embed.add_field(
                    name="Automation",
                    value="Not configured.",
                    inline=False
                )

            await interaction.response.send_message(
                embed=embed,
                ephemeral=True,
                allowed_mentions=(
                    discord.AllowedMentions.none()
                )
            )

        except ValueError as exc:

            await interaction.response.send_message(
                str(exc), ephemeral=True
            )
