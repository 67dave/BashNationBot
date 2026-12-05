"""Shared battlefield intelligence for Discord and BNSN."""

def analyze(report):
    events = []
    names = {}
    levels = {}
    previous_attacks = set()

    for team in (report["own"], report["enemy"]):
        for member in team.get("members", []):
            names[member["tag"]] = member["name"]
            levels[member["tag"]] = member.get("townhallLevel")

    previous = (0, 0)
    deficits = {"ours": 0, "theirs": 0}
    streaks = {"ours": 0, "theirs": 0}
    run_side = None
    run_stars = 0

    def add(attack, category, message):
        events.append({
            "order": attack["order"],
            "side": attack["side"],
            "category": category,
            "message": message,
            "score": attack["score_after"]
        })

    for attack in report["attacks"]:
        side = attack["side"]
        other = "theirs" if side == "ours" else "ours"

        team = report["own"] if side == "ours" else report["enemy"]
        clan = team["name"]

        score = attack["score_after"]
        margin = score[0] - score[1]

        attacker = attack.get("attackerTag")
        defender = attack.get("defenderTag")
        player = attack["player"]
        target = attack["defender"]

        stars = attack["stars"]
        gained = attack["new_stars"]

        if stars == 3:
            streaks[side] += 1

            if streaks[side] in (3, 5, 7, 10, 15, 20, 30):
                add(
                    attack,
                    "Triple streak",
                    f"{clan}: {streaks[side]} consecutive team "
                    "perfect attacks."
                )
        else:
            streaks[side] = 0

        if gained > 0:
            if run_side != side:
                run_side = side
                run_stars = 0

            before = run_stars
            run_stars += gained

            for threshold in (9, 15, 21, 30):
                if before < threshold <= run_stars:
                    add(
                        attack,
                        "Offensive momentum",
                        f"{clan} has scored {run_stars} "
                        "unanswered stars."
                    )

        for watched in ("ours", "theirs"):
            m = margin if watched == "ours" else -margin

            watched_name = (
                report["own"]["name"]
                if watched == "ours"
                else report["enemy"]["name"]
            )

            if m < 0:
                deficits[watched] = max(
                    deficits[watched], -m
                )

            elif deficits[watched] > 0:
                if deficits[watched] >= 5:
                    add(
                        attack,
                        "Comeback",
                        f"{watched_name} erased its "
                        f"{deficits[watched]}-star deficit."
                    )

                deficits[watched] = 0

        if attack.get("lead_change"):
            add(
                attack,
                "Lead change",
                f"{player} puts {clan} ahead."
            )

        if (
            score[0] == score[1]
            and previous[0] != previous[1]
        ):
            add(
                attack,
                "Equalizer",
                f"{player} ties the war at "
                f"{score[0]} stars each."
            )

        if stars == 3:
            a_th = levels.get(attacker)
            d_th = levels.get(defender)

            if a_th and d_th and d_th > a_th:
                add(
                    attack,
                    "Giant Slayer",
                    f"{player} triples {target}: "
                    f"TH{a_th} vs TH{d_th}."
                )

            if (defender, attacker) in previous_attacks:
                add(
                    attack,
                    "Revenge attack",
                    f"{player} triples {target}, "
                    "who previously attacked their base."
                )

        previous_attacks.add((attacker, defender))
        previous = score

    return events


def outlook(report, allowance, state):
    result = {}

    for key, team in (
        ("ours", report["own"]),
        ("theirs", report["enemy"])
    ):
        remaining = sum(
            max(0, allowance - len(m.get("attacks", [])))
            for m in team.get("members", [])
        )

        if state == "warEnded":
            remaining = 0

        stars = team["stars"]

        ceiling = min(
            stars + 3 * remaining,
            3 * len(
                report["enemy" if key == "ours" else "own"]
                .get("members", [])
            )
        )

        result[key] = {
            "stars": stars,
            "remaining": remaining,
            "ceiling": ceiling
        }

    a = result["ours"]
    b = result["theirs"]

    result["clinched"] = (
        "ours" if a["stars"] > b["ceiling"]
        else "theirs" if b["stars"] > a["ceiling"]
        else None
    )

    result["stars_to_guarantee_win"] = max(
        0, b["ceiling"] + 1 - a["stars"]
    )

    return result
