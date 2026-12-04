import discord
from discord import app_commands

import ai_commentary as ai

GREEN = 0x39FF14


def register(bot, war_group, clan_tag):

    group = app_commands.Group(
        name="ai",
        description="BashNation AI administration"
    )

    @war_group.command(
        name="ai-preview",
        description="Privately preview AI sports commentary"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def preview(interaction: discord.Interaction):

        await interaction.response.defer(
            ephemeral=True, thinking=True
        )

        try:

            embed, reason = await ai.preview(clan_tag)

            if embed is None:

                await interaction.followup.send(
                    reason, ephemeral=True
                )

                return

            await interaction.followup.send(
                content=(
                    f"Fallback: {reason}"
                    if reason else None
                ),
                embed=embed,
                ephemeral=True,
                allowed_mentions=(
                    discord.AllowedMentions.none()
                )
            )

        except Exception:

            ai.log.exception("AI preview failed")

            await interaction.followup.send(
                "Unable to generate AI preview.",
                ephemeral=True
            )

    @group.command(
        name="status",
        description="Check AI configuration"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def status(interaction: discord.Interaction):

        config = ai.settings()

        embed = discord.Embed(
            title="BASH NATION | AI Status",
            color=GREEN
        )

        fields = [
            (
                "API key configured",
                "Yes" if config["key"] else "No"
            ),
            ("Model", config["model"]),
            (
                "Automatic publication setting",
                "Enabled" if config["enabled"]
                else "Disabled"
            ),
            ("Integration", "Private preview + restricted test channel"),
            (
                "Monthly allowance",
                f"${config['budget']:.2f}"
            ),
            (
                "Daily request limit",
                config["daily_limit"]
            )
        ]

        for name, value in fields:

            embed.add_field(
                name=name,
                value=str(value),
                inline=False
            )

        await interaction.response.send_message(
            embed=embed, ephemeral=True
        )

    @group.command(
        name="usage",
        description="View estimated AI spending"
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def usage(interaction: discord.Interaction):

        totals = ai.usage()
        config = ai.settings()

        embed = discord.Embed(
            title="BASH NATION | AI Usage",
            color=GREEN
        )

        fields = [
            ("Today's requests", totals["daily_requests"]),
            (
                "Monthly requests",
                totals["monthly_requests"]
            ),
            ("Input tokens", totals["input_tokens"]),
            ("Output tokens", totals["output_tokens"]),
            (
                "Estimated spend and reservations",
                f"${totals['estimated_cost']:.6f}"
            ),
            (
                "Monthly allowance",
                f"${config['budget']:.2f}"
            ),
            (
                "Remaining allowance",
                f"${max(0, config['budget'] - totals['estimated_cost']):.4f}"
            )
        ]

        for name, value in fields:

            embed.add_field(
                name=name,
                value=str(value),
                inline=False
            )

        embed.set_footer(
            text=(
                "UTC periods | Local estimates only | "
                "Excludes earlier terminal tests"
            )
        )

        await interaction.response.send_message(
            embed=embed, ephemeral=True
        )

    bot.tree.add_command(group)
