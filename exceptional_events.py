"""Priority battlefield notification decisions."""

import battlefield_intelligence as battlefield


def detect(report, cursor, allowance):

    recent = [
        a for a in report["attacks"]
        if a["order"] > cursor
    ]

    if not recent:
        return []

    levels = {}

    for team in (report["own"], report["enemy"]):
        for member in team.get("members", []):
            levels[member["tag"]] = member.get(
                "townhallLevel", 0
            )

    alerts = []

    def add(order, category, message):

        alerts.append({
            "order": order,
            "category": category,
            "message": message
        })

    for attack in recent:

        a_th = levels.get(
            attack["attackerTag"], 0
        )

        d_th = levels.get(
            attack["defenderTag"], 0
        )

        if (
            attack["side"] == "ours"
            and attack["stars"] == 3
            and a_th > 0
            and d_th - a_th >= 2
        ):
            add(
                attack["order"],
                "Exceptional Giant Slayer",
                f"{attack['player']}: "
                f"TH{a_th} triples TH{d_th} "
                f"{attack['defender']}."
            )

        if (
            attack["side"] == "theirs"
            and attack["stars"] <= 1
            and a_th >= d_th > 0
        ):
            add(
                attack["order"],
                "Exceptional defensive hold",
                f"{attack['defender']} holds "
                f"TH{a_th} {attack['player']} "
                f"to {attack['stars']} stars."
            )

    for event in battlefield.analyze(report):

        if event["order"] <= cursor:
            continue

        category = event["category"]
        message = event["message"]

        if category in ("Comeback", "Lead change"):

            add(event["order"], category, message)

        elif category == "Triple streak":

            if "5 consecutive" in message:
                add(event["order"], category, message)

        elif category == "Offensive momentum":

            import re

            match = re.search(
                r"(\d+) unanswered stars",
                message
            )

            if match and int(match.group(1)) >= 15:
                add(event["order"], category, message)

    outlook = battlefield.outlook(
        report, allowance, "inWar"
    )

    if outlook["clinched"] == "ours":

        previous_scores = [
            a["score_after"]
            for a in report["attacks"]
            if a["order"] <= cursor
        ]

        previous_ours = (
            previous_scores[-1][0]
            if previous_scores else 0
        )

        previous_theirs = (
            previous_scores[-1][1]
            if previous_scores else 0
        )

        enemy_attacks_since = sum(
            a["side"] == "theirs"
            for a in recent
        )

        prior_remaining = (
            outlook["theirs"]["remaining"]
            + enemy_attacks_since
        )

        prior_ceiling = min(
            previous_theirs + 3 * prior_remaining,
            3 * len(report["own"]["members"])
        )

        if previous_ours <= prior_ceiling:
            add(
                report["max_order"],
                "Victory clinched",
                "The opposition can no longer "
                "match our star total."
            )

    return alerts
