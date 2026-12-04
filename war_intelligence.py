import json
import sqlite3

from pathlib import Path
from collections import defaultdict

DB_PATH = Path(__file__).resolve().parent / "data" / "clan.db"


def plural(count, singular, multiple=None):
    return singular if count == 1 else (
        multiple or singular + "s"
    )


def analyze(war, clan_tag):

    clan = war["clan"]
    enemy = war["opponent"]

    if enemy["tag"] == clan_tag:
        clan, enemy = enemy, clan

    if clan["tag"] != clan_tag:
        raise ValueError("Clan is not in this war.")

    own_tag = clan["tag"]
    enemy_tag = enemy["tag"]

    names = {}
    attacks = []

    for side in (clan, enemy):
        for member in side.get("members", []):
            names[member["tag"]] = member.get(
                "name", member["tag"]
            )

            for attack in member.get("attacks", []):
                attacks.append({
                    **attack,
                    "side": side["tag"],
                    "player": names[member["tag"]]
                })

    attacks.sort(key=lambda a: a["order"])

    best = {}
    scores = {own_tag: 0, enemy_tag: 0}
    stats = defaultdict(lambda: {
        "attacks": 0,
        "stars": 0,
        "new_stars": 0,
        "triples": 0,
        "destruction": 0
    })

    timeline = []
    highlights = []

    previous_leader = None
    last_non_tied_leader = None
    triple_streaks = {
        own_tag: 0,
        enemy_tag: 0
    }

    longest_streaks = {
        own_tag: 0,
        enemy_tag: 0
    }

    lead_changes = 0
    equalizers = 0

    for attack in attacks:

        side = attack["side"]
        target = attack["defenderTag"]
        stars = attack.get("stars", 0)
        destruction = attack.get(
            "destructionPercentage", 0
        )

        key = (side, target)
        previous_best = best.get(key, 0)

        new_stars = max(0, stars - previous_best)

        best[key] = max(stars, previous_best)
        scores[side] += new_stars

        s = stats[side]
        s["attacks"] += 1
        s["stars"] += stars
        s["new_stars"] += new_stars
        s["destruction"] += destruction

        if stars == 3:
            s["triples"] += 1
            triple_streaks[side] += 1
        else:
            triple_streaks[side] = 0

        longest_streaks[side] = max(
            longest_streaks[side],
            triple_streaks[side]
        )

        if scores[own_tag] > scores[enemy_tag]:
            leader = own_tag
        elif scores[enemy_tag] > scores[own_tag]:
            leader = enemy_tag
        else:
            leader = None

        events = []

        if stars == 3:
            events.append("perfect_attack")

        if new_stars > 0 and previous_best > 0:
            events.append("scoring_cleanup")

        if new_stars == 0:
            events.append("no_new_stars")

        if leader is None and previous_leader:
            equalizers += 1
            events.append("equalizer")

        if leader and leader != previous_leader:

            if (
                last_non_tied_leader
                and leader != last_non_tied_leader
            ):
                lead_changes += 1
                events.append("lead_change")
            else:
                events.append("takes_lead")

        if leader:
            last_non_tied_leader = leader

        record = {
            "order": attack["order"],
            "side": side,
            "player": attack["player"],
            "player_tag": attack.get("attackerTag"),
            "defender": names.get(target, target),
            "stars": stars,
            "destruction": destruction,
            "previous_best": previous_best,
            "new_stars": new_stars,
            "our_score": scores[own_tag],
            "enemy_score": scores[enemy_tag],
            "events": events
        }

        timeline.append(record)

        if events:
            highlights.append(record)

        previous_leader = leader

    team_size = war.get("teamSize", 0)
    allowed = (
        team_size
        * war.get("attacksPerMember", 1)
    )

    def team_report(side):

        tag = side["tag"]
        s = dict(stats[tag])

        used = s["attacks"]

        remaining = (
            0 if war.get("state") == "warEnded"
            else max(0, allowed - used)
        )

        current = side.get("stars", 0)

        improvements = sorted(
            [
                3 - value
                for (team, target), value in best.items()
                if team == tag
            ]
            + [3] * max(
                0,
                team_size - sum(
                    team == tag for team, target in best
                )
            ),
            reverse=True
        )

        upper_bound = min(
            team_size * 3,
            current + sum(improvements[:remaining])
        )

        s.update({
            "tag": tag,
            "name": side.get("name"),
            "score": current,
            "reconstructed_score": scores[tag],
            "destruction_percentage": side.get(
                "destructionPercentage", 0
            ),
            "remaining": remaining,
            "maximum_possible_stars": upper_bound,
            "longest_triple_streak": longest_streaks[tag],
            "triple_rate": (
                round(100 * s["triples"] / used, 2)
                if used else None
            ),
            "average_stars": (
                round(s["stars"] / used, 2)
                if used else None
            ),
            "average_destruction": (
                round(s["destruction"] / used, 2)
                if used else None
            )
        })

        return s

    own_report = team_report(clan)
    enemy_report = team_report(enemy)

    orders = [a["order"] for a in attacks]

    complete_orders = (
        orders == list(range(1, len(orders) + 1))
    )

    verified = (
        complete_orders
        and own_report["score"] == scores[own_tag]
        and enemy_report["score"] == scores[enemy_tag]
    )

    return {
        "state": war.get("state"),
        "own": own_report,
        "opponent": enemy_report,
        "lead_changes": lead_changes,
        "equalizers": equalizers,
        "timeline": timeline,
        "highlights": highlights,
        "score_verified": verified,
        "attack_order_complete": complete_orders,
        "star_margin": (
            own_report["score"] - enemy_report["score"]
        )
    }


def current_analysis(clan_tag):

    db = sqlite3.connect(
        DB_PATH.as_uri() + "?mode=ro",
        uri=True,
        timeout=10
    )

    try:
        rows = db.execute("""
            SELECT war_id, raw_json, updated_at
            FROM wars
            WHERE state='inWar'
            ORDER BY end_time ASC
        """).fetchall()
    finally:
        db.close()

    for war_id, raw, updated_at in rows:
        war = json.loads(raw)

        tags = (
            war.get("clan", {}).get("tag"),
            war.get("opponent", {}).get("tag")
        )

        if clan_tag not in tags:
            continue

        report = analyze(war, clan_tag)
        report["war_id"] = war_id
        report["updated_at"] = updated_at

        return report

    return None


def print_report(report):

    if report is None:
        print("No active war found.")
        return

    print("\nBASH NATION | BATTLE INTELLIGENCE")
    print("=" * 42)
    print("War:", report["war_id"])
    print("Data updated:", report["updated_at"])
    print("Score verified:", report["score_verified"])

    for side in ("own", "opponent"):

        team = report[side]

        print("\n" + team["name"])
        print("Score:", team["score"])
        print("Reconstructed:", team["reconstructed_score"])
        print("Attacks used:", team["attacks"])
        print("Attacks remaining:", team["remaining"])
        print("Perfect attacks:", team["triples"])
        print("Triple rate:", team["triple_rate"])
        print("Average stars:", team["average_stars"])
        print("New stars:", team["new_stars"])
        print("Maximum possible stars:",
              team["maximum_possible_stars"])
        print("Longest triple streak:",
              team["longest_triple_streak"])

    print("\nBATTLE DEVELOPMENTS")
    print("Lead changes:", report["lead_changes"])
    print("Equalizers:", report["equalizers"])
    print("Star margin:", report["star_margin"])

    print("\nATTACK TIMELINE")

    for attack in report["timeline"]:
        print(
            f"#{attack['order']} | "
            f"{attack['player']} vs "
            f"{attack['defender']} | "
            f"{attack['stars']} stars | "
            f"+{attack['new_stars']} new | "
            f"{attack['our_score']}-"
            f"{attack['enemy_score']} | "
            f"{', '.join(attack['events'])}"
        )


if __name__ == "__main__":
    print_report(current_analysis("#YOURCLANTAG"))
