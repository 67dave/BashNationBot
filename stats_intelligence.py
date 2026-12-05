"""BNSN interactive family-wide CWL statistics."""

import json
import sqlite3

from pathlib import Path
from datetime import datetime
from collections import defaultdict
from zoneinfo import ZoneInfo

import live_feed

BASE = Path(__file__).resolve().parent
DB = BASE / "data/clan.db"
EASTERN = ZoneInfo("America/New_York")


def current_season():
    return datetime.now(EASTERN).strftime("%Y-%m")


def registry():

    return {
        item["tag"]: item["role"]
        for item in json.loads(
            (BASE / "family_clans.json").read_text()
        )
    }


def collect(season=None, include_live=False):

    season = season or current_season()

    clans = registry()
    players = {}
    skipped = 0
    covered = set()

    with sqlite3.connect(
        DB.as_uri() + "?mode=ro",
        uri=True,
        timeout=15
    ) as db:

        db.row_factory = sqlite3.Row

        rows = db.execute("""
            SELECT war_tag, round_number,
                   state, raw_json
            FROM family_wars
            WHERE substr(season, 1, 7)=?
            ORDER BY end_time, war_tag
        """, (season,)).fetchall()

    for row in rows:

        state = row["state"]

        if state != "warEnded":

            if not (
                include_live and state == "inWar"
            ):
                continue

        war = json.loads(row["raw_json"])

        for side in ("clan", "opponent"):

            team = war.get(side, {})
            clan_tag = team.get("tag")

            if clan_tag not in clans:
                continue

            try:

                report = live_feed.analyze(
                    war, "CWL", clan_tag
                )

                own = report["own"]
                enemy = report["enemy"]

                if (
                    len(report["ours"]) != own["attacks"]
                    or len(report["theirs"]) != enemy["attacks"]
                ):
                    raise ValueError("Incomplete history")

            except Exception:
                skipped += 1
                continue

            covered.add((clan_tag, row["war_tag"]))

            opponents = {
                m["tag"]: m
                for m in enemy.get("members", [])
            }

            for member in own.get("members", []):

                tag = member["tag"]
                key = (clan_tag, tag)

                if key not in players:

                    players[key] = {
                        "tag": tag,
                        "name": member["name"],
                        "clan": own["name"],
                        "clan_tag": clan_tag,
                        "th": member.get("townhallLevel"),
                        "wars": 0,
                        "attacks": 0,
                        "missed": 0,
                        "stars": 0,
                        "triples": 0,
                        "destruction": 0,
                        "higher_attempts": 0,
                        "higher_triples": 0,
                        "fastest_triple": None,
                        "defenses": 0,
                        "defense_stars": 0,
                        "defense_destruction": 0,
                        "holds": 0,
                        "history": []
                    }

                p = players[key]

                p["name"] = member["name"]
                p["th"] = member.get("townhallLevel")
                p["wars"] += 1

                attacks = member.get("attacks", [])

                if state == "warEnded":
                    p["missed"] += max(0, 1-len(attacks))

                for attack in attacks:

                    stars = attack["stars"]
                    destruction = attack["destructionPercentage"]

                    p["attacks"] += 1
                    p["stars"] += stars
                    p["destruction"] += destruction

                    target = opponents.get(
                        attack["defenderTag"], {}
                    )

                    target_th = target.get("townhallLevel")
                    attacker_th = member.get("townhallLevel")

                    higher = (
                        target_th is not None
                        and attacker_th is not None
                        and target_th > attacker_th
                    )

                    if higher:
                        p["higher_attempts"] += 1

                    if stars == 3:

                        p["triples"] += 1

                        if higher:
                            p["higher_triples"] += 1

                        duration = attack.get("duration")

                        if isinstance(duration, int) and duration > 0:

                            fastest = p["fastest_triple"]

                            if fastest is None or duration < fastest:
                                p["fastest_triple"] = duration

                    p["history"].append({
                        "round": row["round_number"],
                        "opponent": enemy["name"],
                        "stars": stars,
                        "destruction": destruction,
                        "state": state
                    })

                incoming = [
                    a for a in report["theirs"]
                    if a["defenderTag"] == tag
                ]

                if incoming:

                    strongest = max(
                        incoming,
                        key=lambda a: (
                            a["stars"],
                            a["destructionPercentage"]
                        )
                    )

                    p["defenses"] += 1

                    p["defense_stars"] += strongest["stars"]

                    p["defense_destruction"] += (
                        strongest["destructionPercentage"]
                    )

                    if strongest["stars"] < 3:
                        p["holds"] += 1

    for p in players.values():

        attacks = p["attacks"]
        defenses = p["defenses"]

        p["triple_rate"] = (
            100 * p["triples"] / attacks
            if attacks else None
        )

        p["average_stars"] = (
            p["stars"] / attacks
            if attacks else None
        )

        p["average_destruction"] = (
            p["destruction"] / attacks
            if attacks else None
        )

        p["average_defense_stars"] = (
            p["defense_stars"] / defenses
            if defenses else None
        )

    return {
        "season": season,
        "players": list(players.values()),
        "covered_wars": len(covered),
        "skipped": skipped
    }


def find_player(players, query):

    query = query.strip().casefold()

    exact = [
        p for p in players
        if p["name"].casefold() == query
        or p["tag"].casefold().lstrip("#")
        == query.lstrip("#")
    ]

    if exact:
        return exact

    return [
        p for p in players
        if query in p["name"].casefold()
    ]


def leaderboard(players, minimum_attacks=2):

    return sorted(
        [
            p for p in players
            if p["attacks"] >= minimum_attacks
        ],
        key=lambda p: (
            -p["average_stars"],
            -p["average_destruction"],
            -p["attacks"],
            p["tag"]
        )
    )
