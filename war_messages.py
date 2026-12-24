"""Proven war facts for the bot's Discord messages: certain results, exact star ceilings, bases cleared.

Uses the live Unified War Intelligence engine through newsroom_outcome. If the engine
cannot prove something, every function returns its input unchanged or empty text.
"""
import json
import logging
import sqlite3
from contextlib import closing

import newsroom_outcome

log = logging.getLogger("war_messages")


def facts(war, kind, clan_tag):
    """Verified outcome with both clan names, or None."""
    try:
        outcome = newsroom_outcome.engine().war_outcome(
            war, clan_tag, war_type="CWL" if str(kind).upper() == "CWL" else "REGULAR")
        if not outcome["evidence_complete"]:
            return None
        own, enemy = war["clan"], war["opponent"]
        if own["tag"] != clan_tag:
            own, enemy = enemy, own
        proven = newsroom_outcome.certain(outcome, own["name"], enemy["name"])
        limit, size = outcome["mathematical_bounds"], outcome["war_size"]
        side = {k: dict(cleared=outcome["sides"][k]["unique_bases_cleared"], repeats=outcome["sides"][k]["repeat_triples"],
                        ceiling=limit[k + "_upper"]["stars"]) for k in ("own", "opponent")}
        leader = None
        if outcome["lead_basis"] == "destruction":
            leader = own["name"] if outcome["current_leader"] == "OWN" else enemy["name"]
        return dict(state=outcome["state"], size=size, own=side["own"], opponent=side["opponent"],
                    certain=proven, destruction_leader=leader)
    except Exception as error:
        log.warning("War facts unavailable: %s", error)
        return None


def tighten(outlook, war, kind, clan_tag):
    """Exact ceilings and a proven result for a war in progress."""
    found = facts(war, kind, clan_tag) if war.get("state") == "inWar" else None
    if not found:
        return outlook
    out = dict(outlook, ours=dict(outlook["ours"], ceiling=found["own"]["ceiling"]),
               theirs=dict(outlook["theirs"], ceiling=found["opponent"]["ceiling"]), certain=found["certain"])
    out["clinched"] = {"WIN_LOCKED": "ours", "LOSS_LOCKED": "theirs", "DRAW_LOCKED": "draw"}.get(found["state"])
    out["stars_to_guarantee_win"] = max(0, out["theirs"]["ceiling"] + 1 - out["ours"]["stars"])
    return out


def cleared(war, kind, clan_tag, key):
    """'Bases cleared: 24/35' as an extra line, or nothing."""
    found = facts(war, kind, clan_tag)
    return f"\nBases cleared: {found[key]['cleared']}/{found['size']}" if found else ""


def cleared_text(war, kind, clan_tag):
    found = facts(war, kind, clan_tag)
    return f" and cleared {found['own']['cleared']} of {found['size']} bases" if found else ""


def on_destruction(war, kind, clan_tag, safe):
    found = facts(war, kind, clan_tag)
    leader = found and found["destruction_leader"]
    return f" {safe(leader)} leads on destruction." if leader else ""


def current(intelligence, clan_tag):
    """The current-war report used by /war commands, with proven facts attached."""
    report = intelligence.current_analysis(clan_tag)
    if not report:
        return report
    try:
        with closing(sqlite3.connect(intelligence.DB_PATH.as_uri() + "?mode=ro", uri=True, timeout=10)) as db:
            raw, kind = db.execute("SELECT raw_json,war_type FROM wars WHERE war_id=?", (report["war_id"],)).fetchone()
        report["facts"] = facts(json.loads(raw), kind, clan_tag)
    except Exception as error:
        log.warning("War facts unavailable: %s", error)
    return report


def triples_line(report, key, team):
    """Triples with repeats named, when they are proven."""
    found = report.get("facts")
    if not found:
        return f"Perfect attacks: {team['triples']}\n"
    repeats = found[key]["repeats"]
    note = f" ({repeats} on bases already cleared)" if repeats else ""
    return f"Triples: {team['triples']}{note}\nBases cleared: **{found[key]['cleared']}/{found['size']}**\n"


def ceiling(report, key, team):
    found = report.get("facts")
    return found[key]["ceiling"] if found else team["maximum_possible_stars"]
