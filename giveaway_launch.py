"""Temporary production onboarding and synthetic demo, single existing bot session."""
import asyncio
import json
import logging
import secrets
from pathlib import Path

import discord
from discord import app_commands
import giveaway_tickets as tickets

DEMO_GUILD = None
DEMO_CHANNEL = None
PRODUCTION_COMMANDS = frozenset({"create", "events", "event", "rules", "confirm-rules", "review", "automatic", "approve-coverage", "automation-status", "configure", "countdown", "result", "verify-claim", "complete", "cancel"})
LABEL = "TEST — NO ACTUAL PRIZE"
ENTRIES = ("Demo Thunder", "Demo Archer", "Demo Titan", "Demo Shadow", "Demo Phoenix")
CONFIG = None
LEGACY = None
log = logging.getLogger(__name__)


def configure(legacy):
    global CONFIG, LEGACY, DEMO_GUILD, DEMO_CHANNEL
    config = json.loads(Path(__file__).with_name("giveaway-launch.json").read_text())
    if set(config) != {"production_guild", "admin_channel", "owner", "demo_channel"}:
        raise ValueError("Invalid launch configuration")
    if any(type(x) is not int or not 10**16 <= x < 2**64 for x in config.values()):
        raise ValueError("Invalid Discord IDs")
    if config["production_guild"] == legacy:
        raise ValueError("Legacy guild mismatch or production guild equals demo")
    CONFIG, LEGACY = config, legacy
    DEMO_GUILD, DEMO_CHANNEL = legacy, config["demo_channel"]


def allowed(guild, channel, user, name, subcommand=None):
    if CONFIG is None:
        return False
    if name == "giveaway-rehearsal":
        return (guild, channel, user) == (DEMO_GUILD, DEMO_CHANNEL, CONFIG["owner"])
    if guild == LEGACY or guild is None:
        return True  # preserve existing demo and DM behavior
    return ((guild, channel, user) == (CONFIG["production_guild"], CONFIG["admin_channel"], CONFIG["owner"])
            and (name == "bot-ready" or (name == "giveaway" and subcommand in PRODUCTION_COMMANDS)))


def is_production(guild):
    return CONFIG is not None and str(guild) == str(CONFIG["production_guild"])


class GuardTree(app_commands.CommandTree):
    async def interaction_check(self, interaction):
        data = interaction.data or {}
        options = data.get("options") or []
        sub = options[0].get("name") if options and options[0].get("type") == 1 else None
        if allowed(interaction.guild_id, interaction.channel_id, interaction.user.id, data.get("name"), sub):
            return True
        if not interaction.response.is_done():
            await interaction.response.send_message("Not enabled in this server or channel.", ephemeral=True)
        return False


async def rehearsal(send, sleep=asyncio.sleep, choose=secrets.randbelow, delay=300):
    # No real events, member records, API requests or database writes.
    await send(f"🎁 **{LABEL} | Giveaway scheduled**\nEntries lock in 5 minutes. The winner follows 5 minutes later.")
    await sleep(delay)
    await send(f"🔒 **{LABEL} | Entries locked**\n"
               "The final war has been confirmed (simulated).\n"
               "**5 eligible players — 335 lottery balls:**\n"
               + "\n".join(f"{tickets.bounds(i)[0]:03}–{tickets.bounds(i)[1]:03} — {name}" for i,name in enumerate(ENTRIES))
               + "\nDrawing in 5 minutes. No further entries accepted.")
    await sleep(delay)
    number = choose(len(ENTRIES)*tickets.TICKETS_PER_PLAYER)+1
    winner = ENTRIES[(number-1)//tickets.TICKETS_PER_PLAYER]
    await send(f"🏆 **{LABEL} | Winning number**\n**{number:03} — {winner}**\n"
               "Congratulations! For a real giveaway, contact clan leadership within the configured claim period.")


def register_demo(bot):
    guild = discord.Object(id=DEMO_GUILD)
    active = None

    @bot.tree.command(name="giveaway-rehearsal", description="Run a synthetic 10-minute giveaway", guild=guild)
    async def run(interaction: discord.Interaction, confirm: bool):
        nonlocal active
        if not allowed(interaction.guild_id, interaction.channel_id, interaction.user.id,
                       "giveaway-rehearsal") or not confirm:
            await interaction.response.send_message("Rehearsal not authorized or not confirmed.", ephemeral=True)
            return
        if active and not active.done():
            await interaction.response.send_message("Rehearsal already running.", ephemeral=True)
            return
        channel = interaction.channel
        if not isinstance(channel, discord.TextChannel) or channel.guild.id != DEMO_GUILD or channel.id != DEMO_CHANNEL:
            await interaction.response.send_message("Incorrect test channel.", ephemeral=True)
            return
        p = channel.permissions_for(channel.guild.me)
        if not (p.view_channel and p.send_messages):
            await interaction.response.send_message("Bot needs View Channel and Send Messages.", ephemeral=True)
            return

        async def send(message):
            await channel.send(message, allowed_mentions=discord.AllowedMentions.none())

        async def job():
            try:
                await rehearsal(send)
            except Exception:
                log.exception("Synthetic rehearsal failed; no automatic retry")

        # Reserve the slot before yielding; no parallel draws.
        active = asyncio.create_task(job())
        await interaction.response.send_message("Test started in this channel. No real drawing or prize.", ephemeral=True)


def register_production(bot):
    guild = discord.Object(id=CONFIG["production_guild"])

    @bot.tree.command(name="bot-ready", description="Private launch connectivity check", guild=guild)
    async def ready(interaction: discord.Interaction):
        if not allowed(interaction.guild_id, interaction.channel_id, interaction.user.id, "bot-ready"):
            await interaction.response.send_message("Not authorized.", ephemeral=True)
            return
        await interaction.response.send_message(
            "BashNation Bot connected. Giveaway admin commands are enabled in this channel.", ephemeral=True)

    group = bot.tree.get_command("giveaway")
    if not isinstance(group, app_commands.Group):
        raise RuntimeError("Existing giveaway group missing")
    bot.tree.add_command(group, guild=guild)

    lock = asyncio.Lock()
    synced = False

    async def sync_if_present():
        nonlocal synced
        async with lock:
            if synced or bot.get_guild(guild.id) is None:
                return
            try:
                await bot.tree.sync(guild=guild)
                synced = True
                log.info("Production onboarding command synced")
            except Exception:
                log.exception("Production onboarding sync failed")

    @bot.listen("on_ready")
    async def on_ready():
        await sync_if_present()

    @bot.listen("on_guild_join")
    async def on_guild_join(joined):
        if joined.id == guild.id:
            await sync_if_present()
