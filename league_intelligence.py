import json
import sqlite3

from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "data" / "clan.db"


def collect(clan_tag):

    db = sqlite3.connect(
        DB_PATH.as_uri() + "?mode=ro",
        uri=True,
        timeout=10
    )

    try:
        season = db.execute("""
            SELECT season_id, season,
                   last_seen, raw_json
            FROM cwl_seasons
            WHERE clan_tag=?
            ORDER BY season DESC, last_seen DESC
            LIMIT 1
        """, (clan_tag,)).fetchone()

        if not season:
            return None

        season_id, label, updated, raw = season

        group = json.loads(raw)

        wars = db.execute("""
            SELECT war_tag, round_number, raw_json
            FROM cwl_wars
            WHERE season_id=?
            ORDER BY round_number, war_tag
        """, (season_id,)).fetchall()

        standings = db.execute("""
            SELECT standings_json, observed_at
            FROM cwl_standings_history
            WHERE season_id=?
            ORDER BY observed_at DESC LIMIT 1
        """, (season_id,)).fetchone()

    finally:
        db.close()

    teams = {}

    for clan in group.get("clans", []):

        tag = clan["tag"]

        teams[tag] = {
            "tag": tag,
            "name": clan.get("name", tag),
            "attacks": 0,
            "triples": 0,
            "attack_stars": 0,
            "attack_destruction": 0,
            "defenses": 0,
            "holds": 0,
            "defense_stars": 0,
            "defense_destruction": 0,
            "completed": 0,
            "active": 0,
            "wins": 0,
            "losses": 0,
            "draws": 0,
            "stars": 0,
            "bonus": 0,
            "destruction": 0,
            "active_remaining": 0,
            "active_potential": 0,
            "players": {},
            "matchups": []
        }

    sizes = set()

    for war_tag, round_number, raw in wars:

        war = json.loads(raw)

        state = war.get("state")

        a = war.get("clan", {})
        b = war.get("opponent", {})

        if a.get("tag") not in teams:
            continue

        if b.get("tag") not in teams:
            continue

        size = war.get("teamSize", 0)

        if size:
            sizes.add(size)

        for own, enemy in ((a, b), (b, a)):

            team = teams[own["tag"]]

            team["matchups"].append({
                "opponent": enemy.get("name"),
                "opponent_tag": enemy["tag"],
                "round": round_number,
                "state": state,
                "score": own.get("stars", 0),
                "enemy_score": enemy.get("stars", 0)
            })

            if state not in ("inWar", "warEnded"):
                continue

            team["stars"] += own.get("stars", 0)

            team["destruction"] += own.get(
                "destructionPercentage", 0
            )

            attacks = []

            for member in own.get("members", []):

                for attack in member.get("attacks", []):

                    attacks.append(attack)

                    stars = attack.get("stars", 0)

                    team["attacks"] += 1
                    team["attack_stars"] += stars

                    team["attack_destruction"] += (
                        attack.get(
                            "destructionPercentage", 0
                        )
                    )

                    if stars == 3:
                        team["triples"] += 1

                    player = team["players"].setdefault(
                        member["tag"],
                        {
                            "name": member.get(
                                "name", member["tag"]
                            ),
                            "attacks": 0,
                            "triples": 0,
                            "stars": 0
                        }
                    )

                    player["attacks"] += 1
                    player["stars"] += stars

                    if stars == 3:
                        player["triples"] += 1

            for member in enemy.get("members", []):

                for attack in member.get("attacks", []):

                    stars = attack.get("stars", 0)

                    team["defenses"] += 1
                    team["defense_stars"] += stars

                    team["defense_destruction"] += (
                        attack.get(
                            "destructionPercentage", 0
                        )
                    )

                    if stars < 3:
                        team["holds"] += 1

            if state == "warEnded":

                team["completed"] += 1

                ours = (
                    own.get("stars", 0),
                    own.get("destructionPercentage", 0)
                )

                theirs = (
                    enemy.get("stars", 0),
                    enemy.get("destructionPercentage", 0)
                )

                if ours > theirs:
                    team["wins"] += 1
                    team["bonus"] += 10

                elif ours < theirs:
                    team["losses"] += 1

                else:
                    team["draws"] += 1

            if state == "inWar":

                team["active"] += 1

                remaining = max(
                    0,
                    size * war.get(
                        "attacksPerMember", 1
                    ) - len(attacks)
                )

                team["active_remaining"] += remaining

                # Conservative upper bound, not prediction.
                team["active_potential"] += max(
                    0,
                    min(
                        size * 3 - own.get("stars", 0),
                        remaining * 3
                    )
                )

    total_rounds = len(teams) - 1

    # Standard CWL round-robin and consistent war size.
    team_size = next(iter(sizes)) if len(sizes) == 1 else None

    for team in teams.values():

        attacks = team["attacks"]
        defenses = team["defenses"]

        team["total_stars"] = (
            team["stars"] + team["bonus"]
        )

        team["triple_rate"] = (
            100 * team["triples"] / attacks
            if attacks else None
        )

        team["average_stars"] = (
            team["attack_stars"] / attacks
            if attacks else None
        )

        team["average_destruction"] = (
            team["attack_destruction"] / attacks
            if attacks else None
        )

        team["hold_rate"] = (
            100 * team["holds"] / defenses
            if defenses else None
        )

        team["average_conceded"] = (
            team["defense_stars"] / defenses
            if defenses else None
        )

        future = max(
            0, total_rounds
            - team["completed"]
            - team["active"]
        )

        team["future_rounds"] = future
        team["minimum_total"] = team["total_stars"]

        team["maximum_total"] = (
            team["total_stars"]
            + team["active_potential"]
            + future * team_size * 3
            + 10 * (future + team["active"])
            if team_size else None
        )

    ranked = sorted(
        teams.values(),
        key=lambda t: (
            -t["total_stars"],
            -t["destruction"],
            t["tag"]
        )
    )

    previous = None
    rank = 0

    for index, team in enumerate(ranked, 1):

        score = (
            team["total_stars"],
            team["destruction"]
        )

        if score != previous:
            rank = index

        team["rank"] = rank
        previous = score

    failures = None

    if standings:
        payload = json.loads(standings[0])
        failures = payload.get("failed_requests")

    return {
        "season": label,
        "updated": updated,
        "teams": teams,
        "ranked": ranked,
        "team_size": team_size,
        "total_rounds": total_rounds,
        "failures": failures
    }


def find_clan(report, query):

    query = query.strip().casefold()

    teams = report["teams"].values()

    exact = [
        t for t in teams
        if t["name"].casefold() == query
        or t["tag"].casefold().lstrip("#")
        == query.lstrip("#")
    ]

    if exact:
        return exact

    return [
        t for t in teams
        if query in t["name"].casefold()
    ]


def rank_bounds(report, clan_tag):

    own = report["teams"][clan_tag]

    others = [
        t for t in report["ranked"]
        if t["tag"] != clan_tag
    ]

    if any(
        t["maximum_total"] is None
        for t in report["ranked"]
    ):
        return None

    best = 1 + sum(
        t["minimum_total"] > own["maximum_total"]
        for t in others
    )

    worst = 1 + sum(
        t["maximum_total"] >= own["minimum_total"]
        for t in others
    )

    return best, worst


if __name__ == "__main__":

    report = collect("#YOURCLANTAG")

    if not report:
        raise SystemExit("No CWL archive found.")

    print("BASH NATION | LEAGUE INTELLIGENCE")
    print("Season:", report["season"])
    print("War size:", report["team_size"])
    print("League rounds:", report["total_rounds"])

    for team in report["ranked"]:

        print(
            "\n", team["rank"], team["name"],
            "| Stars:", team["total_stars"],
            "| Attacks:", team["attacks"],
            "| Triples:", team["triples"],
            "| Holds:", team["holds"]
        )

        print(
            "Season scoring bounds:",
            team["minimum_total"],
            "-",
            team["maximum_total"]
        )

    print(
        "\nBashNation rank bounds:",
        rank_bounds(report, "#YOURCLANTAG")
    )

    print("\nLeague analysis completed.")
