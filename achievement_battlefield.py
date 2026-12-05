"""Finalized CWL battlefield recognition."""

import json
import sqlite3

from collections import defaultdict
from contextlib import closing

import achievement_tracker as tracker

SPEED_THRESHOLD = 90


def candidates():

    results = []
    campaigns = defaultdict(dict)

    with closing(sqlite3.connect(
        tracker.DB.as_uri() + "?mode=ro",
        uri=True,
        timeout=15
    )) as db:

        rows = db.execute("""
            SELECT war_tag, season, round_number,
                   observed_at, raw_json
            FROM family_wars
            WHERE state='warEnded'
            ORDER BY end_time, war_tag
        """).fetchall()

    for war_tag, season, round_no, observed, raw in rows:

        war = json.loads(raw)

        if war.get("state") != "warEnded":
            continue

        for own_side, enemy_side in (
            ("clan", "opponent"),
            ("opponent", "clan")
        ):

            own = war.get(own_side, {})
            enemy = war.get(enemy_side, {})

            clan = own.get("tag")

            if clan not in tracker.CLANS:
                continue

            members = own.get("members", [])
            opponents = enemy.get("members", [])

            own_attacks = [
                attack
                for member in members
                for attack in member.get("attacks", [])
            ]

            enemy_attacks = [
                attack
                for member in opponents
                for attack in member.get("attacks", [])
            ]

            if (
                len(own_attacks) != own.get("attacks")
                or len(enemy_attacks) != enemy.get("attacks")
            ):
                continue

            targets = {
                m["tag"]: m for m in opponents
            }

            for player in members:

                tag = player["tag"]
                name = player["name"]
                th = player.get("townhallLevel")

                def emit(
                    category, headline,
                    detail, event_key, evidence
                ):

                    results.append({
                        "id": tracker.achievement_id(
                            "battlefield",
                            category,
                            clan,
                            tag,
                            event_key
                        ),
                        "category": category,
                        "clan_tag": clan,
                        "player_tag": tag,
                        "player_name": name,
                        "headline": headline,
                        "detail": detail,
                        "detected_at": observed,
                        "evidence": {
                            "war_tag": war_tag,
                            "season": season,
                            "round": round_no,
                            "opponent": enemy.get("name"),
                            **evidence
                        }
                    })

                attacks = player.get("attacks", [])

                if isinstance(round_no, int):

                    key = (
                        clan, tag, season[:7]
                    )

                    campaigns[key][round_no] = {
                        "name": name,
                        "triple": (
                            len(attacks) == 1
                            and attacks[0]["stars"] == 3
                        ),
                        "war": war_tag,
                        "observed": observed
                    }

                for attack in attacks:

                    if attack.get("stars") != 3:
                        continue

                    target = targets.get(
                        attack.get("defenderTag"), {}
                    )

                    target_th = target.get(
                        "townhallLevel"
                    )

                    order = attack.get("order")

                    if order is None:
                        continue

                    event_key = [war_tag, order]

                    evidence = {
                        "attack": attack,
                        "attacker_th": th,
                        "defender_th": target_th,
                        "defender_name": target.get("name")
                    }

                    if (
                        isinstance(th, int)
                        and isinstance(target_th, int)
                        and target_th > th
                    ):

                        emit(
                            "Giant Slayer",
                            f"{name} defeats a higher TH",
                            f"TH{th} triples TH{target_th} "
                            f"(+{target_th-th} TH levels).",
                            event_key,
                            evidence
                        )

                    duration = attack.get("duration")

                    if (
                        isinstance(duration, int)
                        and 0 < duration <= SPEED_THRESHOLD
                    ):

                        emit(
                            "Speed Demon",
                            f"{name} delivers a rapid triple",
                            f"Three stars in {duration} seconds.",
                            event_key,
                            evidence
                        )

                incoming = [
                    (member, attack)
                    for member in opponents
                    for attack in member.get("attacks", [])
                    if attack.get("defenderTag") == tag
                ]

                if incoming:

                    attacker, strongest = max(
                        incoming,
                        key=lambda pair: (
                            pair[1]["stars"],
                            pair[1]["destructionPercentage"]
                        )
                    )

                    attacker_th = attacker.get(
                        "townhallLevel"
                    )

                    if (
                        isinstance(th, int)
                        and isinstance(attacker_th, int)
                        and attacker_th >= th
                        and strongest["stars"] <= 1
                    ):

                        emit(
                            "Defensive Stand",
                            f"{name} delivers a defensive hold",
                            f"TH{th} holds TH{attacker_th} "
                            f"to {strongest['stars']} stars "
                            f"and "
                            f"{strongest['destructionPercentage']}%.",
                            war_tag,
                            {
                                "attack": strongest,
                                "attacker_tag": attacker["tag"],
                                "attacker_th": attacker_th,
                                "defender_th": th
                            }
                        )

    for (clan, tag, season), rounds in campaigns.items():

        streak = []

        for round_no, info in sorted(rounds.items()):

            if not info["triple"]:
                streak = []
                continue

            if streak and round_no != streak[-1][0] + 1:
                streak = []

            streak.append((round_no, info))

            if len(streak) not in (3, 5, 7):
                continue

            count = len(streak)
            wars = [entry["war"] for _, entry in streak]

            results.append({
                "id": tracker.achievement_id(
                    "triple_streak",
                    clan, tag, season, wars
                ),
                "category": "Triple Threat",
                "clan_tag": clan,
                "player_tag": tag,
                "player_name": info["name"],
                "headline": (
                    f"{info['name']} reaches "
                    f"{count} consecutive triples"
                ),
                "detail": (
                    f"CWL rounds {streak[0][0]}–{round_no}: "
                    f"{count} consecutive perfect attacks."
                ),
                "detected_at": info["observed"],
                "evidence": {
                    "season": season,
                    "wars": wars,
                    "first_round": streak[0][0],
                    "last_round": round_no,
                    "triples": count
                }
            })

    return results
