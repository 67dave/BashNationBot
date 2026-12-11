"""Deterministic final-round CWL qualification targets."""

from itertools import product

import destruction_intelligence as di

VERSION = "0.19N-A1"

RESULTS = ("A", "B", "DRAW")


def ahead(value, score, tie):

    return int(
        value > score
        or (value == score and tie)
    )


def validate_schedule(raw, rows, rnd):

    clans = [
        c["tag"] for c in raw["clans"]
    ]

    rounds = raw["rounds"]

    if rnd != len(rounds):
        return False

    if (
        len(clans) < 2
        or len(clans) % 2
        or len(set(clans)) != len(clans)
        or len(rounds) != len(clans) - 1
    ):
        return False

    expected = {}

    for number, rr in enumerate(rounds, 1):

        tags = rr.get("warTags", [])

        if len(tags) != len(clans) // 2:
            return False

        for tag in tags:

            if not tag or tag == "#0":
                return False

            if tag in expected:
                return False

            expected[tag] = number

    actual = {
        r["war_tag"]: r["round_number"]
        for r in rows
    }

    return (
        len(actual) == len(rows)
        and actual == expected
    )


def analyze(base, matches, target, totals=None):

    own = next(
        m for m in matches
        if target in m[:2]
    )

    others = [
        m for m in matches if m is not own
    ]

    a, b, outcomes = own

    own_side = "A" if target == a else "B"
    opponent = b if target == a else a

    tie_min = dict.fromkeys(base, 0)
    tie_max = dict.fromkeys(base, 1)

    if totals is not None:

        for rival in base:

            if rival == target:
                continue

            status = di.compare(
                totals[target], totals[rival]
            )

            if status.startswith("A SECURED"):
                tie_max[rival] = 0

            elif status.startswith("B SECURED"):
                tie_min[rival] = 1

    own_options = []

    for x, y, winner in outcomes:

        points = x if own_side == "A" else y
        rival_points = y if own_side == "A" else x

        won = winner == own_side

        battle = points - 10 * int(won)

        own_options.append({
            "battle": battle,
            "total": base[target] + points,
            "opponent_total": (
                base[opponent] + rival_points
            ),
            "result": winner,
            "won": won,
        })

    floor = min(
        o["total"] for o in own_options
    )

    ceiling = max(
        o["total"] for o in own_options
    )

    scores = {
        o["total"] for o in own_options
    }

    tables = []
    relevant = []

    for c, d, options in others:

        possible = sorted({
            result for _, _, result in options
        })

        max_c = max(
            base[c] + x
            for x, _, _ in options
        )

        max_d = max(
            base[d] + y
            for _, y, _ in options
        )

        matters = (
            max_c >= floor
            or max_d >= floor
        )

        choices = (
            possible
            if matters and len(possible) > 1
            else ["ANY"]
        )

        table = {}

        for result in ["ANY"] + [
            x for x in choices if x != "ANY"
        ]:

            selected = [
                (base[c] + x, base[d] + y)
                for x, y, r in options
                if result == "ANY" or r == result
            ]

            for score in scores:

                low = min(
                    ahead(x, score, tie_min[c])
                    + ahead(y, score, tie_min[d])
                    for x, y in selected
                )

                high = max(
                    ahead(x, score, tie_max[c])
                    + ahead(y, score, tie_max[d])
                    for x, y in selected
                )

                table[(result, score)] = (
                    low, high
                )

        tables.append(table)
        relevant.append((c, d, choices))

    def evaluate(conditions, require_win):

        records = {}

        for o in own_options:

            if require_win and not o["won"]:
                continue

            score = o["total"]

            low = 1 + ahead(
                o["opponent_total"],
                score,
                tie_min[opponent]
            )

            high = 1 + ahead(
                o["opponent_total"],
                score,
                tie_max[opponent]
            )

            for i, result in enumerate(conditions):

                lo, hi = tables[i][
                    (result, score)
                ]

                low += lo
                high += hi

            battle = o["battle"]

            if battle not in records:

                records[battle] = {
                    "best": low,
                    "worst": high,
                }

            else:

                records[battle]["best"] = min(
                    records[battle]["best"], low
                )

                records[battle]["worst"] = max(
                    records[battle]["worst"], high
                )

        return records

    unconditional = evaluate(
        ["ANY"] * len(others), False
    )

    conditional_win = evaluate(
        ["ANY"] * len(others), True
    )

    scenarios = []

    for conditions in product(*[
        choices
        for _, _, choices in relevant
    ]):

        labels = [
            (c, d, result)
            for (c, d, _), result in zip(
                relevant, conditions
            )
            if result != "ANY"
        ]

        scenarios.append({
            "conditions": labels,
            "records": evaluate(
                conditions, True
            ),
        })

    battle_scores = sorted(unconditional)

    no_win = {
        o["battle"]
        for o in own_options
        if not o["won"]
    }

    guaranteed_win = next(
        (
            score for score in battle_scores
            if all(
                s not in no_win
                for s in battle_scores
                if s >= score
            )
        ),
        None
    )

    return {
        "floor": floor,
        "ceiling": ceiling,
        "opponent": opponent,
        "minimum_battle": min(battle_scores),
        "maximum_battle": max(battle_scores),
        "guaranteed_win": guaranteed_win,
        "unconditional": unconditional,
        "conditional_win": conditional_win,
        "scenarios": scenarios,
    }


def thresholds(records, places):

    if not records:
        return None, None

    possible = [
        s for s, r in records.items()
        if r["best"] <= places
    ]

    ordered = sorted(records)

    guaranteed = next(
        (
            score for score in ordered
            if all(
                records[s]["worst"] <= places
                for s in ordered
                if s >= score
            )
        ),
        None
    )

    return (
        min(possible) if possible else None,
        guaranteed
    )


def render(base, matches, target, totals,
           names, places):

    r = analyze(
        base, matches, target, totals
    )

    lines = [
        "===== FINAL ROUND QUALIFICATION TARGETS =====",
        f"Engine version: {VERSION}",
        "Validated final scheduled round.",
        "Stars are derived from archived matchup data.",
        "Guaranteed targets cover conservative outcome bounds.",
        "Possible targets are not proof of attainability.",
        "All conditional targets assume our own war victory.",
        "",
        f"Own opponent: {names[r['opponent']]}",
        f"Current battle stars: {r['minimum_battle']}",
        f"Maximum battle stars: {r['maximum_battle']}",
        f"Final CWL star bounds: "
        f"{r['floor']}-{r['ceiling']}",
    ]

    def target_line(label, score):

        if score is None:

            lines.append(
                label + ": No target within current bounds"
            )

        else:

            lines.append(
                f"{label}: {score} battle stars"
                f" (+{score-r['minimum_battle']})"
            )

    target_line(
        "Guaranteed own war victory",
        r["guaranteed_win"]
    )

    for label, count in (
        ("PRIMARY QUALIFICATION TARGET", places),
        ("FIRST PLACE", 1),
    ):

        lines.extend([
            "",
            label,
            f"Required finishing position: Top {count}",
        ])

        possible, guaranteed = thresholds(
            r["unconditional"], count
        )

        target_line(
            "Minimum score not excluded by bounds",
            possible
        )

        target_line(
            "Unconditional guarantee",
            guaranteed
        )

        _, guaranteed = thresholds(
            r["conditional_win"], count
        )

        target_line(
            "Guarantee assuming own victory",
            guaranteed
        )

        lines.append(
            "COMBINED RIVAL RESULT SCENARIOS"
        )

        for scenario in r["scenarios"]:

            conditions = scenario["conditions"]

            if not conditions:
                continue

            for a, b, result in conditions:

                outcome = (
                    names[a] + " wins"
                    if result == "A"
                    else names[b] + " wins"
                    if result == "B"
                    else names[a] + " / "
                         + names[b] + " draw"
                )

                lines.append("  " + outcome)

            possible, guaranteed = thresholds(
                scenario["records"], count
            )

            target_line(
                "  Minimum possible target",
                possible
            )

            target_line(
                "  Guaranteed target",
                guaranteed
            )

            if possible is None:

                lines.append(
                    "  TARGET ELIMINATED WITHIN THESE BOUNDS"
                )

            lines.append("")

    lines.append(
        "===== END OF FINAL ROUND QUALIFICATION TARGETS ====="
    )

    return lines
