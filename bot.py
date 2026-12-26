import os
import secrets
import logging
import bot_store
import tracking
from discord.ext import tasks
from urllib.parse import quote

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = int(os.getenv("DISCORD_GUILD_ID"))
COC_API_TOKEN = os.getenv("COC_API_TOKEN")
CLAN_TAG = os.getenv("CLAN_TAG", "#YOURCLANTAG")

logging.basicConfig(level=logging.INFO)

GREEN = 0x39FF14

class ClashAPIError(Exception):
    pass


async def coc_get(endpoint):
    if not COC_API_TOKEN:
        raise ClashAPIError("Clash API token is missing.")

    url = f"https://api.clashofclans.com/v1/{endpoint}"

    headers = {
        "Authorization": f"Bearer {COC_API_TOKEN}",
        "Accept": "application/json"
    }

    try:
        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=20)
        ) as session:
            async with session.get(url, headers=headers) as response:
                if response.status == 403:
                    raise ClashAPIError(
                        "API access denied. Check your API key "
                        "and authorized public IP address."
                    )

                if response.status != 200:
                    raise ClashAPIError(
                        f"Clash API returned HTTP {response.status}."
                    )

                return await response.json()

    except (aiohttp.ClientError, TimeoutError) as exc:
        raise ClashAPIError(
            "Could not connect to the Clash of Clans API."
        ) from exc


class BashNationBot(commands.Bot):

    async def setup_hook(self):
        guild = discord.Object(id=GUILD_ID)
        self.tree.copy_global_to(guild=guild)
        synced = await self.tree.sync(guild=guild)
        print(f"Registered {len(synced)} top-level commands.")


bot = BashNationBot(
    command_prefix="!",
    intents=discord.Intents.default()
)


@bot.event
async def on_ready():
    print(f"Connected as {bot.user}")
    print("BASH NATION Bot is online!")

    await bot.change_presence(
        activity=discord.Game("Clash of Clans")
    )


@bot.tree.command(name="ping", description="Check bot status")
async def ping(interaction: discord.Interaction):
    await interaction.response.send_message(
        f"🟢 BASH NATION Bot is online!\n"
        f"Latency: {round(bot.latency * 1000)} ms"
    )


@bot.tree.command(
    name="clan",
    description="View live BASH NATION clan statistics"
)
async def clan(interaction: discord.Interaction):
    await interaction.response.defer(thinking=True)

    try:
        data = await coc_get(
            f"clans/{quote(CLAN_TAG, safe='')}"
        )

        embed = discord.Embed(
            title=data["name"],
            description=data.get("description", ""),
            color=GREEN
        )

        badge = data.get("badgeUrls", {}).get("medium")
        if badge:
            embed.set_thumbnail(url=badge)

        embed.add_field(
            name="Clan Level",
            value=data.get("clanLevel", "N/A")
        )
        embed.add_field(
            name="Members",
            value=f"{data.get('members', 0)}/50"
        )
        embed.add_field(
            name="Clan Points",
            value=f"{data.get('clanPoints', 0):,}"
        )
        embed.add_field(
            name="War Wins",
            value=data.get("warWins", "N/A")
        )
        embed.add_field(
            name="Win Streak",
            value=data.get("warWinStreak", "N/A")
        )
        embed.add_field(
            name="War League",
            value=data.get("warLeague", {}).get("name", "N/A")
        )

        embed.set_footer(text=CLAN_TAG)

        await interaction.followup.send(embed=embed)

    except ClashAPIError as error:
        await interaction.followup.send(str(error))


giveaway = app_commands.Group(
    name="giveaway",
    description="BASH NATION clan giveaways"
)


@giveaway.command(
    name="random",
    description="Randomly select a current clan member"
)
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
async def random_giveaway(interaction: discord.Interaction):
    await interaction.response.defer(thinking=True)

    try:
        data = await coc_get(
            f"clans/{quote(CLAN_TAG, safe='')}/members"
        )

        members = data.get("items", [])

        if not members:
            await interaction.followup.send(
                "No eligible clan members were found."
            )
            return

        winner = secrets.choice(members)

        tracking.save_giveaway(
            winner, members, interaction.user.id
        )

        embed = discord.Embed(
            title="🎉 BASH NATION Giveaway",
            description=(
                f"Congratulations, **{winner['name']}**!\n\n"
                "You have been randomly selected as our winner!"
            ),
            color=GREEN
        )

        embed.add_field(
            name="🏆 Winner",
            value=winner["name"],
            inline=False
        )
        embed.add_field(
            name="Player Tag",
            value=winner["tag"]
        )
        embed.add_field(
            name="Town Hall",
            value=winner.get("townHallLevel", "N/A")
        )
        embed.add_field(
            name="Eligible Members",
            value=len(members)
        )
        embed.add_field(
            name="Chance of Winning",
            value=f"{100 / len(members):.2f}%"
        )
        embed.set_footer(
            text=f"Random draw | Requested by {interaction.user.display_name}"
        )
        embed.timestamp = discord.utils.utcnow()

        logging.info(
            "Giveaway winner: %s | Tag: %s | Pool: %s | Drawn by: %s",
            winner["name"],
            winner["tag"],
            len(members),
            interaction.user.id
        )

        await interaction.followup.send(embed=embed)

    except ClashAPIError as error:
        await interaction.followup.send(str(error))


@random_giveaway.error
async def giveaway_error(interaction, error):
    original = getattr(error, "original", error)

    if isinstance(original, discord.NotFound):
        if original.code == 10062:
            logging.warning(
                "Giveaway interaction expired. "
                "Please run the command again."
            )
            return

    if isinstance(error, app_commands.MissingPermissions):
        await interaction.response.send_message(
            "You need Manage Server permission to run giveaways.",
            ephemeral=True
        )
    else:
        logging.error("Giveaway command error: %s", error)
        message = "An unexpected giveaway error occurred."

        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(
                message, ephemeral=True
            )



import giveaway_dashboard
import giveaway_admin
import giveaway_publication

giveaway_dashboard.register(giveaway)
giveaway_admin.register(giveaway, coc_get, CLAN_TAG)
giveaway_publication.register(bot, giveaway)

import giveaway_automation_commands
giveaway_automation_commands.register(giveaway)


import giveaway_autorun

@tasks.loop(minutes=5)
async def giveaway_automation_tracker():

    try:
        await giveaway_autorun.run(bot, coc_get)

    except Exception:
        logging.exception("Giveaway automation error")


@bot.listen("on_ready")
async def start_giveaway_automation():

    if not giveaway_automation_tracker.is_running():
        giveaway_automation_tracker.start()


bot.tree.add_command(giveaway)



@tasks.loop(minutes=5)
async def war_tracker():
    try:
        await tracking.collect_wars(coc_get, CLAN_TAG)
    except Exception:
        logging.exception("War tracking error")


@tasks.loop(hours=6)
async def player_tracker():
    try:
        count = await tracking.collect_players(
            coc_get, CLAN_TAG
        )
        logging.info("Saved %s player profiles", count)
    except Exception as exc:
        tracking.record_check("Players", False, str(exc))
        logging.exception("Player tracking error")


@bot.listen("on_ready")
async def start_tracking():
    if os.path.lexists("/etc/bnsn-core-collectors.external"):
        logging.info("Core owns home-clan collection; Discord collectors disabled")
        return
    if not war_tracker.is_running():
        war_tracker.start()
    if not player_tracker.is_running():
        player_tracker.start()


@bot.tree.command(
    name="tracking",
    description="Check clan data collection status"
)
async def tracking_status(interaction: discord.Interaction):
    wars, completed, players, giveaways, checks = tracking.status()

    embed = discord.Embed(
        title="BASH NATION | Tracking Status",
        color=GREEN
    )

    embed.add_field(name="Recorded wars", value=wars)
    embed.add_field(name="Completed wars", value=completed)
    embed.add_field(name="Tracked players", value=players)
    embed.add_field(name="Recorded giveaways", value=giveaways)

    for checked_at, category, success, detail in checks:
        indicator = "OK" if success else "Check needed"
        embed.add_field(
            name=f"{category} - {indicator}",
            value=f"{checked_at[:19]} UTC - {detail[:500]}",
            inline=False
        )

    embed.set_footer(
        text="Recorded data may be incomplete during downtime."
    )

    await interaction.response.send_message(embed=embed)


@giveaway.command(
    name="history",
    description="Show recent recorded giveaway winners"
)
async def giveaway_history(interaction: discord.Interaction):
    with bot_store.connect() as db:
        rows = db.execute("""
            SELECT created_at, winner_name, winner_tag,
                   eligible_count
            FROM giveaways
            ORDER BY id DESC LIMIT 10
        """).fetchall()

    embed = discord.Embed(
        title="BASH NATION | Giveaway History",
        color=GREEN
    )

    if not rows:
        embed.description = "No recorded giveaways yet."

    for date, name, tag, count in rows:
        embed.add_field(
            name=f"{name} ({tag})",
            value=f"{date[:10]} | {count} eligible players",
            inline=False
        )

    await interaction.response.send_message(embed=embed)





import commentary
import summary

with bot_store.connect() as _db:
    _db.executescript("""
        CREATE TABLE IF NOT EXISTS giveaways (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT,
            method TEXT,
            winner_tag TEXT,
            winner_name TEXT,
            eligible_count INTEGER,
            eligible_json TEXT,
            requested_by TEXT
        );
    """)

commentary.initialize()
summary.initialize()

war_group = app_commands.Group(
    name="war",
    description="BASH NATION war commentary"
)


@war_group.command(
    name="status",
    description="Show current war status"
)
async def war_status(interaction: discord.Interaction):
    record = commentary.current_war(CLAN_TAG)

    if not record:
        await interaction.response.send_message(
            "No active war found.", ephemeral=True
        )
        return

    _, war, kind = record

    await interaction.response.send_message(
        embed=commentary.build_message(war, kind, CLAN_TAG),
        ephemeral=True
    )



@war_group.command(
    name="preview",
    description="Privately preview war commentary"
)
@app_commands.choices(mode=[
    app_commands.Choice(name="Detailed", value="detailed"),
    app_commands.Choice(name="Summary", value="summary"),
    app_commands.Choice(name="Urgent reminder", value="urgent")
])
async def war_preview(
    interaction: discord.Interaction,
    mode: str = "detailed"
):
    record = commentary.current_war(CLAN_TAG)

    if not record:
        await interaction.response.send_message(
            "No active war found.", ephemeral=True
        )
        return

    _, war, kind = record

    if mode in ("summary", "urgent"):
        embed = summary.build_message(
            war, kind, CLAN_TAG,
            "one-hour" if mode == "urgent" else "six-hour"
        )
        embed.title = "PREVIEW | " + embed.title
    else:
        embed = commentary.build_message(
            war, kind, CLAN_TAG, "update"
        )

    await interaction.response.send_message(
        embed=embed, ephemeral=True
    )


@war_group.command(
    name="configure",
    description="Enable war commentary in this channel"
)
@app_commands.checks.has_permissions(manage_guild=True)
@app_commands.choices(mode=[
    app_commands.Choice(name="Summary", value="summary"),
    app_commands.Choice(name="Detailed", value="detailed")
])
async def war_configure(
    interaction: discord.Interaction,
    mode: str = "detailed"
):
    if not isinstance(
        interaction.channel, discord.TextChannel
    ):
        await interaction.response.send_message(
            "Please use a server text channel.",
            ephemeral=True
        )
        return

    guild_id = interaction.guild_id
    channel_id = interaction.channel_id

    with bot_store.connect() as db:
        detail = db.execute(
            "SELECT channel_id FROM commentary_channels "
            "WHERE guild_id=?",
            (str(guild_id),)
        ).fetchone()

    other_channel = (
        detail[0] if detail else None
    ) if mode == "summary" else (
        summary.configured_channel(guild_id)
    )

    if other_channel == str(channel_id):
        await interaction.response.send_message(
            "This channel already has the other "
            "commentary mode. Please choose a "
            "separate channel.",
            ephemeral=True
        )
        return

    if mode == "summary":
        summary.configure(guild_id, channel_id)
        message = (
            "Summary announcements enabled here. "
            "You will receive six-hour reminders and "
            "one-hour reminders when attacks remain."
        )
    else:
        commentary.configure(guild_id, channel_id)
        message = (
            "Detailed commentary enabled here. "
            "You will receive battle updates, "
            "reminders and war recaps."
        )

    await interaction.response.send_message(
        message, ephemeral=True
    )


@war_group.command(
    name="disable",
    description="Disable automatic war announcements"
)
@app_commands.checks.has_permissions(manage_guild=True)
@app_commands.choices(mode=[
    app_commands.Choice(name="Summary", value="summary"),
    app_commands.Choice(name="Detailed", value="detailed"),
    app_commands.Choice(name="Both", value="both")
])
async def war_disable(
    interaction: discord.Interaction,
    mode: str = "both"
):
    if mode in ("summary", "both"):
        summary.disable(interaction.guild_id)

    if mode in ("detailed", "both"):
        commentary.disable(interaction.guild_id)

    await interaction.response.send_message(
        f"Automatic {mode} commentary disabled.",
        ephemeral=True
    )


@war_group.command(
    name="commentary",
    description="Post a public war commentary update"
)
@app_commands.checks.has_permissions(manage_guild=True)
async def war_commentary(
    interaction: discord.Interaction
):
    record = commentary.current_war(CLAN_TAG)

    if not record:
        await interaction.response.send_message(
            "No active war found.", ephemeral=True
        )
        return

    _, war, kind = record

    await interaction.response.send_message(
        embed=commentary.build_message(
            war, kind, CLAN_TAG, "update"
        ),
        allowed_mentions=discord.AllowedMentions.none()
    )


@tasks.loop(minutes=5)
async def commentary_tracker():
    try:
        await commentary.publish(bot, CLAN_TAG)
    except Exception:
        logging.exception("Commentary error")

    try:
        await summary.publish(bot, CLAN_TAG)
    except Exception:
        logging.exception("Summary commentary error")



@bot.listen("on_ready")
async def start_commentary():
    if not commentary_tracker.is_running():
        commentary_tracker.start()


import war_intelligence_commands
war_intelligence_commands.register(war_group, CLAN_TAG)

bot.tree.add_command(war_group)


import cwl_commands
cwl_commands.register(bot, CLAN_TAG)

import player_intelligence_commands
player_intelligence_commands.register(bot, CLAN_TAG)

import ai_commands
ai_commands.register(bot, war_group, CLAN_TAG)

import newsroom_commands
import system_health
newsroom_commands.register(bot)
system_health.register(bot)

import live_feed
live_feed.register(bot, war_group, CLAN_TAG)

import family_feed
family_feed.register(bot, war_group)

import opponent_commands

opponent_commands.register(war_group)

import family_command_center
family_command_center.register(war_group)



import stats_commands
stats_commands.register(bot)

import achievement_publication
achievement_publication.register(bot)

import replay_commands
replay_commands.register(bot)

import replay_scout
replay_scout.register(bot, CLAN_TAG)



import identity_commands
identity_commands.register(bot, CLAN_TAG)


bot.run(DISCORD_TOKEN)
