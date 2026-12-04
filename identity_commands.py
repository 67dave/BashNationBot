import discord
from discord import app_commands
import player_identity as identity
import logging

log = logging.getLogger("identity_commands")


def safe(value):
    return discord.utils.escape_markdown(str(value))


async def reply(interaction, message):
    await interaction.response.send_message(
        message,
        ephemeral=True,
        allowed_mentions=discord.AllowedMentions.none()
    )


async def authorized(interaction):
    if not interaction.guild:
        await reply(
            interaction,
            "Use this command in the clan server."
        )
        return False

    if not interaction.user.guild_permissions.manage_guild:
        await reply(
            interaction,
            "This command requires Manage Server permission."
        )
        return False

    return True


def register(bot, clan_tag):
    identity.initialize()

    group = app_commands.Group(
        name="link",
        description="Clash account and Discord identity management"
    )

    async def player_choices(interaction, current):
        try:
            members = identity.roster(clan_tag)

            matches = [
                app_commands.Choice(
                    name=f"{m['name']} ({tag})"[:100],
                    value=tag
                )
                for tag, m in members.items()
                if current.casefold() in
                f"{m['name']} {tag}".casefold()
            ]

            return matches[:25]

        except Exception:
            log.exception("Roster autocomplete failed")
            return []

    @group.command(
        name="player",
        description="Request to link your Clash account"
    )
    @app_commands.autocomplete(player=player_choices)
    @app_commands.guild_only()
    async def player(
        interaction: discord.Interaction,
        player: str
    ):
        try:
            member = identity.resolve(clan_tag, player)

            identity.request(
                interaction.guild_id,
                member["tag"],
                interaction.user.id
            )

            await reply(
                interaction,
                f"Link request submitted for "
                f"**{safe(member['name'])}** "
                f"(`{member['tag']}`).\n"
                "Leadership approval is required."
            )

        except ValueError as exc:
            await reply(interaction, str(exc))

    @group.command(
        name="assign",
        description="Link a Discord member to a Clash account"
    )
    @app_commands.autocomplete(player=player_choices)
    @app_commands.guild_only()
    async def assign(
        interaction: discord.Interaction,
        member: discord.Member,
        player: str
    ):
        if not await authorized(interaction):
            return

        if member.bot:
            await reply(
                interaction, "Cannot link a bot account."
            )
            return

        try:
            account = identity.resolve(clan_tag, player)

            identity.assign(
                interaction.guild_id,
                account["tag"],
                member.id,
                interaction.user.id
            )

            await reply(
                interaction,
                f"✅ **{safe(account['name'])}** "
                f"(`{account['tag']}`) is now linked "
                f"to {member.mention}."
            )

        except ValueError as exc:
            await reply(interaction, str(exc))

    @group.command(
        name="approve",
        description="Approve a pending account link"
    )
    @app_commands.autocomplete(player=player_choices)
    @app_commands.guild_only()
    async def approve(
        interaction: discord.Interaction,
        member: discord.Member,
        player: str
    ):
        if not await authorized(interaction):
            return

        if member.bot:
            await reply(
                interaction, "Cannot link a bot account."
            )
            return

        try:
            account = identity.resolve(clan_tag, player)

            identity.assign(
                interaction.guild_id,
                account["tag"],
                member.id,
                interaction.user.id,
                require_request=True
            )

            await reply(
                interaction,
                f"✅ Approved: "
                f"**{safe(account['name'])}** "
                f"— {member.mention}"
            )

        except ValueError as exc:
            await reply(interaction, str(exc))

    async def show_accounts(interaction, member):
        rows = identity.accounts(
            interaction.guild_id, member.id
        )

        if not rows:
            await reply(
                interaction,
                "No linked Clash accounts."
            )
            return

        members = identity.roster(clan_tag)
        lines = [
            f"**Linked accounts for "
            f"{safe(member.display_name)}**"
        ]

        for row in rows[:20]:
            tag = row["player_tag"]
            profile = members.get(tag)

            name = (
                safe(profile.get("name", tag))
                if profile else tag
            )

            status = (
                "Current clan member"
                if profile
                else "Not on latest clan roster"
            )

            lines.append(
                f"• **{name}** (`{tag}`) — {status}"
            )

        if len(rows) > 20:
            lines.append(
                f"{len(rows)-20} additional accounts."
            )

        await reply(interaction, "\n".join(lines)[:1900])

    @group.command(
        name="accounts",
        description="View your linked Clash accounts"
    )
    @app_commands.guild_only()
    async def accounts(
        interaction: discord.Interaction
    ):
        await show_accounts(
            interaction, interaction.user
        )

    @group.command(
        name="member",
        description="Look up a Discord member's Clash accounts"
    )
    @app_commands.guild_only()
    async def member(
        interaction: discord.Interaction,
        member: discord.Member
    ):
        if not await authorized(interaction):
            return

        await show_accounts(interaction, member)

    @group.command(
        name="pending",
        description="Review pending account link requests"
    )
    @app_commands.guild_only()
    async def pending(
        interaction: discord.Interaction,
        page: app_commands.Range[int, 1, 100] = 1
    ):
        if not await authorized(interaction):
            return

        rows = identity.pending(interaction.guild_id)

        if not rows:
            await reply(
                interaction, "No pending requests."
            )
            return

        members = identity.roster(clan_tag)
        start = (page - 1) * 10
        lines = [
            f"**Pending requests: {len(rows)} | Page {page}**"
        ]

        for row in rows[start:start+10]:
            tag = row["player_tag"]
            name = safe(
                members.get(tag, {}).get("name", tag)
            )

            lines.append(
                f"• {name} (`{tag}`) "
                f"— <@{row['discord_id']}>"
            )

        if start >= len(rows):
            lines.append("No requests on this page.")

        await reply(interaction, "\n".join(lines))

    @group.command(
        name="roster",
        description="Review linked and unlinked clan players"
    )
    @app_commands.guild_only()
    async def roster(
        interaction: discord.Interaction,
        page: app_commands.Range[int, 1, 100] = 1
    ):
        if not await authorized(interaction):
            return

        members = identity.roster(clan_tag)

        linked = {
            r["player_tag"]: r["discord_id"]
            for r in identity.links(interaction.guild_id)
        }

        current = sum(
            tag in linked for tag in members
        )

        total = len(members)

        coverage = (
            100 * current / total if total else 0
        )

        guests = identity.guests(interaction.guild_id)

        absent = sum(
            tag not in members for tag in linked
        )

        lines = [
            "**BASH NATION | MEMBERSHIP CENTER**",
            "",
            f"Clan accounts: **{total}**",
            f"Linked clan accounts: **{current}**",
            f"Unlinked clan accounts: **{total-current}**",
            f"Linking coverage: **{coverage:.1f}%**",
            f"Approved guests: **{len(guests)}**",
            f"Linked accounts outside roster: **{absent}**",
            "",
            f"**Clan roster | Page {page}**"
        ]

        ordered = sorted(
            members.items(),
            key=lambda item: (
                item[0] in linked,
                item[1].get("name", "").casefold()
            )
        )

        start = (page - 1) * 10

        for tag, profile in ordered[start:start+10]:
            name = safe(profile.get("name", tag))

            status = (
                f"✅ <@{linked[tag]}>"
                if tag in linked else "⚪ Unlinked"
            )

            lines.append(
                f"**{name}** (`{tag}`) — {status}"
            )

        if start >= total:
            lines.append("No players on this page.")

        await reply(interaction, "\n".join(lines))

    @group.command(
        name="guest",
        description="Classify an approved non-clan member"
    )
    @app_commands.guild_only()
    async def guest(
        interaction: discord.Interaction,
        member: discord.Member,
        reason: str = "Approved guest"
    ):
        if not await authorized(interaction):
            return

        if member.bot:
            await reply(
                interaction, "Bots do not need guest status."
            )
            return

        try:
            identity.guest(
                interaction.guild_id,
                member.id,
                interaction.user.id,
                reason
            )

            await reply(
                interaction,
                f"✅ {member.mention} "
                f"is classified as an approved guest."
            )

        except ValueError as exc:
            await reply(interaction, str(exc))

    @group.command(
        name="unlink",
        description="Remove an existing player association"
    )
    @app_commands.guild_only()
    async def unlink(
        interaction: discord.Interaction,
        player_tag: str
    ):
        if not await authorized(interaction):
            return

        try:
            tag = identity.normalize_tag(player_tag)

            identity.unlink(
                interaction.guild_id,
                tag,
                interaction.user.id
            )

            await reply(
                interaction,
                f"✅ `{tag}` unlinked. "
                "Historical records preserved."
            )

        except ValueError as exc:
            await reply(interaction, str(exc))

    @group.error
    async def identity_error(interaction, error):
        log.error(
            "Identity command failed: %s", error,
            exc_info=error
        )

        message = (
            "The identity command could not be completed. "
            "Please check the bot logs."
        )

        if interaction.response.is_done():
            await interaction.followup.send(
                message, ephemeral=True
            )
        else:
            await reply(interaction, message)

    bot.tree.add_command(group)

    log.info("Player identity commands registered")
