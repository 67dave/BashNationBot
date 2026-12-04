import json
import sqlite3
from pathlib import Path
from collections import defaultdict

DB_PATH = Path(__file__).resolve().parent / "data" / "clan.db"


def empty_stats(tag, name):
    return {
        "tag": tag,
        "name": name,
        "wars": 0,
        "completed_wars": 0,
        "attacks": 0,
        "allowed_completed": 0,
        "used_completed": 0,
        "missed": 0,
        "stars": 0,
        "new_stars": 0,
        "triples": 0,
        "destruction": 0,
        "higher_th": 0,
        "equal_th": 0,
        "lower_th": 0,
        "higher_th_triples": 0,
        "defenses": 0,
        "defense_stars": 0,
        "defense_destruction": 0,
        "holds": 0,
        "current_streak": 0,
        "longest_streak": 0,
        "history": []
    }


def collect(clan_tag, mode="all"):

    db = sqlite3.connect(
        DB_PATH.as_uri() + "?mode=ro",
        uri=True,
        timeout=10
    )

    try:
        rows = db.execute("""
            SELECT war_id, war_type, state,
                   end_time, raw_json
            FROM wars
            WHERE state IN ('inWar', 'warEnded')
            ORDER BY end_time, war_id
        """).fetchall()
    finally:
        db.close()

    players = {}
    unique_wars = {}

    for war_id, kind, state, end, raw in rows:
        war = json.loads(raw)

        own = war.get("clan", {})
        enemy = war.get("opponent", {})

        if enemy.get("tag") == clan_tag:
            own, enemy = enemy, own

        if own.get("tag") != clan_tag:
            continue

        if mode == "cwl" and kind != "CWL":
            continue

        if mode == "regular" and kind != "Regular":
            continue

        key = (end, enemy.get("tag"))

        previous = unique_wars.get(key)

        if previous is None or kind == "CWL":
            unique_wars[key] = (
                war_id, kind, state, end,
                war, own, enemy
            )

    records = sorted(
        unique_wars.values(),
        key=lambda r: (r[3] or "", r[0])
    )

    for record in records:

        war_id, kind, state, end, war, own, enemy = record

        completed = state == "warEnded"

        allowed = war.get(
            "attacksPerMember",
            1 if kind == "CWL" else 2
        )

        own_members = own.get("members", [])
        enemy_members = enemy.get("members", [])

        own_map = {
            m["tag"]: m for m in own_members
        }

        enemy_map = {
            m["tag"]: m for m in enemy_members
        }

        attacks = []

        for member in own_members:

            tag = member["tag"]
            name = member.get("name", tag)

            if tag not in players:
                players[tag] = empty_stats(tag, name)

            p = players[tag]
            p["name"] = name
            p["wars"] += 1

            member_attacks = member.get("attacks", [])

            if completed:
                p["completed_wars"] += 1
                p["allowed_completed"] += allowed
                p["used_completed"] += len(member_attacks)
                p["missed"] += max(
                    0, allowed - len(member_attacks)
                )

            for attack in member_attacks:
                attacks.append((member, attack))

        attacks.sort(
            key=lambda pair: pair[1].get("order", 0)
        )

        best = {}

        for member, attack in attacks:

            p = players[member["tag"]]

            stars = attack.get("stars", 0)
            destruction = attack.get(
                "destructionPercentage", 0
            )

            target = attack.get("defenderTag")
            defender = enemy_map.get(target, {})

            previous_best = best.get(target, 0)
            new_stars = max(0, stars - previous_best)

            best[target] = max(previous_best, stars)

            p["attacks"] += 1
            p["stars"] += stars
            p["new_stars"] += new_stars
            p["destruction"] += destruction

            if stars == 3:
                p["triples"] += 1

            own_th = member.get("townhallLevel")
            enemy_th = defender.get("townhallLevel")

            if own_th is not None and enemy_th is not None:

                if enemy_th > own_th:
                    p["higher_th"] += 1

                    if stars == 3:
                        p["higher_th_triples"] += 1

                elif enemy_th == own_th:
                    p["equal_th"] += 1

                else:
                    p["lower_th"] += 1

            if completed:

                if stars == 3:
                    p["current_streak"] += 1
                else:
                    p["current_streak"] = 0

                p["longest_streak"] = max(
                    p["longest_streak"],
                    p["current_streak"]
                )

            p["history"].append({
                "war_id": war_id,
                "war_type": kind,
                "completed": completed,
                "opponent": enemy.get("name"),
                "defender": defender.get("name"),
                "stars": stars,
                "new_stars": new_stars,
                "destruction": destruction,
                "own_th": own_th,
                "enemy_th": enemy_th,
                "order": attack.get("order"),
                "war_end": end
            })

        for member in enemy_members:

            for attack in member.get("attacks", []):

                target = attack.get("defenderTag")

                if target not in players:
                    continue

                if target not in own_map:
                    continue

                p = players[target]

                stars = attack.get("stars", 0)

                p["defenses"] += 1
                p["defense_stars"] += stars
                p["defense_destruction"] += attack.get(
                    "destructionPercentage", 0
                )

                if stars < 3:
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

        p["hold_rate"] = (
            100 * p["holds"] / defenses
            if defenses else None
        )

        p["average_stars_conceded"] = (
            p["defense_stars"] / defenses
            if defenses else None
        )

        p["reliability"] = (
            100 * p["used_completed"]
            / p["allowed_completed"]
            if p["allowed_completed"] else None
        )

    return players


def find_player(players, query):

    query = query.strip().casefold()

    exact = [
        p for p in players.values()
        if p["name"].casefold() == query
        or p["tag"].casefold().lstrip("#")
        == query.lstrip("#")
    ]

    if exact:
        return exact

    return [
        p for p in players.values()
        if query in p["name"].casefold()
    ]


if __name__ == "__main__":

    players = collect("#YOURCLANTAG")

    print("BASH NATION | PLAYER INTELLIGENCE")
    print("Historical players:", len(players))

    print("\nOFFENSIVE PERFORMANCE")

    ranked = sorted(
        players.values(),
        key=lambda p: (
            p["new_stars"],
            p["triples"]
        ),
        reverse=True
    )

    for p in ranked[:15]:
        print(
            p["name"],
            "| Attacks:", p["attacks"],
            "| Triples:", p["triples"],
            "| New stars:", p["new_stars"],
            "| Defenses:", p["defenses"],
            "| Holds:", p["holds"]
        )

    print("\nAnalysis completed successfully.")
