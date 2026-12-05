"""Finalized war intelligence for Discord."""

import discord
import battlefield_intelligence as battlefield


def safe(value):
    text = str(value).replace("\n", " ").replace("\r", " ")
    text = discord.utils.escape_markdown(text)
    return discord.utils.escape_mentions(
        text.replace("\\#", "#")
    )


def enrich(embed, war, kind, report):

    if war.get("state") != "warEnded":
        return embed

    own = report["own"]
    enemy = report["enemy"]

    ours = report["ours"]
    theirs = report["theirs"]

    attacks = report["attacks"]

    if (
        len(ours) != own.get("attacks")
        or len(theirs) != enemy.get("attacks")
    ):
        return embed

    allowance = war.get(
        "attacksPerMember",
        1 if kind.upper() == "CWL" else 2
    )

    def add(name, lines):

        if isinstance(lines, str):
            lines = [lines]

        chosen = []

        for line in lines:
            candidate = "\n".join(chosen + [line])

            if (
                len(candidate) <= 1024
                and len(embed) + len(name)
                + len(candidate) <= 5900
            ):
                chosen.append(line)

        if chosen and len(embed.fields) < 25:
            embed.add_field(
                name=name,
                value="\n".join(chosen),
                inline=False
            )

    our_score = (
        own["stars"],
        own.get("destructionPercentage", 0)
    )

    their_score = (
        enemy["stars"],
        enemy.get("destructionPercentage", 0)
    )

    won = our_score > their_score
    lost = our_score < their_score

    margins = [
        a["score_after"][0] - a["score_after"][1]
        for a in attacks
    ]

    biggest_lead = max([0] + margins)
    biggest_deficit = -min([0] + margins)

    events = battlefield.analyze(report)

    comebacks = [
        e for e in events
        if e["category"] == "Comeback"
        and e["side"] == "ours"
    ]

    if won and comebacks:
        embed.title = "🏆 COMEBACK VICTORY!"
    elif won:
        embed.title = "🏆 BATTLEFIELD VICTORY!"
    elif lost:
        embed.title = "⚔️ FINAL BATTLEFIELD REPORT — DEFEAT"
    else:
        embed.title = "🤝 FINAL BATTLEFIELD REPORT — DRAW"

    embed.colour = (
        0x39FF14 if won
        else 0xED4245 if lost
        else 0xF1C40F
    )

    story = [
        f"Final score: **{own['stars']}–{enemy['stars']}**",
        f"Largest lead: {biggest_lead} stars",
        f"Largest deficit: {biggest_deficit} stars",
        f"Significant comebacks: {len(comebacks)}"
    ]

    if won and own["stars"] > enemy["stars"]:

        # Identify the last transition into a lead
        # that was never relinquished.

        decisive = None
        previous_margin = 0

        for attack, margin in zip(attacks, margins):

            if previous_margin <= 0 and margin > 0:
                decisive = attack

            previous_margin = margin

        if decisive:
            story.append(
                f"**Decisive lead:** "
                f"{safe(decisive['player'])} "
                f"put the clan ahead "
                f"{decisive['score_after'][0]}–"
                f"{decisive['score_after'][1]}."
            )

    add("🎙️ The story of the war", story)

    for team, records in (
        (own, ours), (enemy, theirs)
    ):
        used = len(records)
        total = allowance * len(team.get("members", []))
        triples = sum(a["stars"] == 3 for a in records)

        rate = 100 * triples / used if used else 0

        add(
            f"📊 {team['name']} performance",
            [
                f"Attacks: {used}/{total}",
                f"Unused attacks: {max(0, total-used)}",
                f"Triples: {triples} ({rate:.1f}%)",
                f"Destruction: "
                f"{team.get('destructionPercentage', 0):.2f}%"
            ]
        )

    categories = (
        "Comeback",
        "Offensive momentum",
        "Triple streak",
        "Revenge attack",
        "Giant Slayer"
    )

    selected = []

    for category in categories:

        matches = [
            e for e in events
            if e["category"] == category
            and e["side"] == "ours"
        ]

        selected.extend(
            matches[-3:] if category == "Comeback"
            else matches[-1:]
        )

    selected.sort(key=lambda e: e["order"])

    add(
        "🔥 Defining battlefield moments",
        [
            f"**{e['category']}** | "
            f"{safe(e['message'])} "
            f"({e['score'][0]}–{e['score'][1]})"
            for e in selected
        ]
    )

    triples = [
        a for a in ours
        if a["stars"] == 3
        and isinstance(a.get("duration"), (int, float))
        and a["duration"] > 0
    ]

    triples.sort(key=lambda a: a["duration"])

    add(
        "⚡ Speed Demons",
        [
            f"**{safe(a['player'])}** — "
            f"{a['duration']}s triple"
            for a in triples[:3]
        ]
    )

    # Retain the strongest recorded enemy result
    # against each attacked base.

    defenses = {}

    for attack in theirs:
        target = attack["defenderTag"]
        previous = defenses.get(target)

        if previous is None or (
            attack["stars"],
            attack["destructionPercentage"]
        ) > (
            previous["stars"],
            previous["destructionPercentage"]
        ):
            defenses[target] = attack

    holds = [
        a for a in defenses.values()
        if a["stars"] < 3
    ]

    holds.sort(
        key=lambda a: (
            a["stars"],
            a["destructionPercentage"]
        )
    )

    add(
        "🛡️ Defensive Heroes",
        [
            f"**{safe(a['defender'])}** — "
            f"{a['stars']}★, "
            f"{a['destructionPercentage']:.0f}% "
            f"conceded"
            for a in holds[:5]
        ]
    )

    if kind.upper() == "CWL":

        bonus = 10 if won else 0

        add(
            "🏆 CWL league contribution",
            [
                f"Battle stars: {own['stars']}",
                f"Victory bonus: +{bonus}",
                f"Total league stars: "
                f"{own['stars'] + bonus}"
            ]
        )

    embed.set_footer(
        text="BNSN | Final Battlefield Intelligence"
    )

    return embed
