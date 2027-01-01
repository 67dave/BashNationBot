"""Public presentation only. The frozen Core pool and secure draw stay authoritative."""
import json
from contextlib import closing
from datetime import datetime
import discord
import giveaway_events as events
import giveaway_tickets as tickets

GREEN = 0x39FF14

def safe(value):
    text = str(value).replace("\r", " ").replace("\n", " ").replace("\t", " ")
    return discord.utils.escape_mentions(discord.utils.escape_markdown(text[:64]))

def roster(event):
    with closing(events.connect()) as db:
        rows = db.execute("""
            SELECT x.player_tag, x.player_name, x.eligible, x.evidence_json
            FROM giveaway_entries x JOIN giveaway_events e ON e.id=x.event_id
            WHERE x.event_id=? AND e.guild_id=? ORDER BY x.player_tag
        """, (event["id"], str(event["guild_id"]))).fetchall()
    if not rows:
        raise ValueError("Frozen records unavailable; no announcement sent")
    eligible = [(i+1, r["player_tag"], r["player_name"]) for i,r in enumerate(r for r in rows if r["eligible"])]
    other = sorted((r["player_name"] for r in rows if not r["eligible"] and json.loads(r["evidence_json"]).get("current_member")), key=str.casefold)
    if not eligible:
        raise ValueError("Empty frozen drawing pool")
    return eligible, other

def fields(embed, title, lines):
    chunk = []
    for line in lines:
        if len("\n".join(chunk+[line])) > 1000:
            embed.add_field(name=title, value="\n".join(chunk), inline=False)
            chunk=[]
        chunk.append(line)
    if chunk:
        embed.add_field(name=title, value="\n".join(chunk), inline=False)

def lock_embed(event, minutes):
    pool, other = roster(event)
    embed = discord.Embed(title="🔒 December Giveaway — Entries Locked" if event["month"]=="2026-12" else "🔒 Giveaway — Entries Locked",
        description=f"The final qualifying war records have been confirmed. Entries are now locked.\n\n**Prize:** {safe(event['prize'])}\n**Eligible players:** {len(pool)}\n**Lottery balls:** {len(pool)*tickets.TICKETS_PER_PLAYER} (001–{len(pool)*tickets.TICKETS_PER_PLAYER:03})\n**Drawing:** in {minutes} minutes after this announcement.\nEach eligible player receives 67 numbered balls and has an equal chance of winning.", color=GREEN)
    fields(embed, "🎟️ Eligible entries", [f"`{tickets.bounds(n-1)[0]:03}–{tickets.bounds(n-1)[1]:03}` — {safe(name)}" for n,tag,name in pool])
    embed.set_footer(text="BashNation Giveaway • Entries cannot be changed after locking")
    return embed

def winner_embed(event, result):
    pool, _ = roster(event)
    matches = [n for n,tag,name in pool if tag == result["winner_tag"]]
    if len(matches)!=1:
        raise ValueError("Winner not found in original numbered pool")
    entries = json.loads(result["pool_json"])
    recorded = [r for r in entries if "winning_number" in r]
    low, high = tickets.bounds(matches[0]-1)
    if len(recorded)!=1 or recorded[0]["player_tag"]!=result["winner_tag"]:
        raise ValueError("Persisted winning ticket unavailable")
    number = recorded[0]["winning_number"]
    if type(number) is not int or not low<=number<=high:
        raise ValueError("Winning ticket outside original range")
    if (recorded[0]["ticket_start"], recorded[0]["ticket_end"]) != (low,high):
        raise ValueError("Recorded range differs from frozen assignment")
    deadline = int(datetime.fromisoformat(result["claim_deadline"]).timestamp())
    embed = discord.Embed(title="🏆 BashNation Giveaway Winner!",
        description=f"**Winning number: {number:03}**\nWinner’s range: {low:03}–{high:03}\n\nCongratulations, **{safe(result['winner_name'])}**!\n\n🎁 **Prize:** {safe(event['prize'])}\n\nContact clan leadership to claim your prize before <t:{deadline}:F>. If it goes unclaimed, a new drawing will be held from the remaining eligible clan members.", color=GREEN)
    embed.set_footer(text=f"Drawing #{result['draw_number']} • Secure random selection")
    return embed
