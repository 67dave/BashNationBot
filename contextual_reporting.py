import postwar_intelligence
import battlefield_intelligence as battlefield
import logging
import discord
import live_feed

import war_messages

log = logging.getLogger("contextual_reporting")


def safe(value):
    text = str(value)
    text = text.replace("\r", " ").replace("\n", " ")
    text = discord.utils.escape_markdown(text)
    text = text.replace("\\#", "#")
    return discord.utils.escape_mentions(text)


def plural(count, word):
    return word if count == 1 else word + "s"


def star_symbols(count):
    return "★" * count + "☆" * (3 - count)


def score_text(score):
    return f"{score[0]}–{score[1]}"


def leader(score):
    if score[0] > score[1]:
        return "ours"
    if score[1] > score[0]:
        return "theirs"
    return None


def analyze_context(report):

    previous = (0, 0)
    last_leader = None
    own_streak = []
    best = {"ours": {}, "theirs": {}}

    for attack in report["attacks"]:

        current = attack["score_after"]
        side = attack["side"]
        target = attack["defenderTag"]

        attack["score_before"] = previous

        attack["previous_best"] = best[side].get(
            target, 0
        )

        best[side][target] = max(
            attack["previous_best"],
            attack["stars"]
        )

        attack["event"] = None

        current_leader = leader(current)

        if current_leader and current_leader != last_leader:

            attack["event"] = (
                "takes_lead" if last_leader is None
                else "lead_change"
            )

        elif (
            leader(previous) is not None
            and current[0] == current[1]
        ):
            attack["event"] = "equalizer"

        if current_leader:
            last_leader = current_leader

        if side == "ours":

            if attack["stars"] == 3:
                own_streak.append(attack["player"])
            else:
                own_streak = []

        attack["own_streak"] = own_streak.copy()

        previous = current

    return own_streak


def attack_significance(attack, own_name, enemy_name):

    before = attack["score_before"]
    after = attack["score_after"]

    ours = attack["side"] == "ours"

    team = own_name if ours else enemy_name

    previous_best = attack["previous_best"]
    new = attack["new_stars"]

    if attack["event"] in (
        "takes_lead", "lead_change"
    ):
        return (
            f"Put {team} ahead, moving the score "
            f"from {score_text(before)} "
            f"to {score_text(after)}."
        )

    if attack["event"] == "equalizer":

        return (
            f"Levelled the star score at "
            f"{score_text(after)}."
        )

    if previous_best > 0 and new > 0:

        return (
            f"Improved the previous result "
            f"of {previous_best} "
            f"{plural(previous_best, 'star')}, "
            f"adding {new} to the scoreboard."
        )

    if new == 0:

        return (
            "No additional stars were earned "
            "on this attack."
        )

    if ours:

        if after[0] < after[1]:

            deficit = after[1] - after[0]

            return (
                f"Reduced our deficit to {deficit} "
                f"{plural(deficit, 'star')}."
            )

        if after[0] > after[1]:

            margin = after[0] - after[1]

            return (
                f"Extended our lead to {margin} "
                f"{plural(margin, 'star')}."
            )

    else:

        if attack["stars"] < 3:

            return (
                f"{safe(attack['defender'])}'s "
                f"base avoided a triple."
            )

    return (
        f"Score after attack: "
        f"{score_text(after)}."
    )


def headline(report, recent, streak):

    own = report["own"]
    enemy = report["enemy"]

    own_name = own["name"]
    enemy_name = enemy["name"]

    ours = [
        a for a in recent if a["side"] == "ours"
    ]

    swings = [
        a for a in recent
        if a["event"] in (
            "takes_lead", "lead_change", "equalizer"
        )
    ]

    if swings:

        latest = swings[-1]

        if own["stars"] > enemy["stars"]:

            if latest["side"] == "ours":

                return (
                    f"🔥 {latest['player']} puts "
                    f"{own_name} ahead!"
                )

            return f"🔥 {own_name} holds the star lead!"

        if enemy["stars"] > own["stars"]:

            return (
                f"⚔️ {enemy_name} moves ahead "
                f"{enemy['stars']}–{own['stars']}"
            )

        return (
            f"⚔️ All square at "
            f"{own['stars']} stars each!"
        )

    triples = [
        a for a in ours if a["stars"] == 3
    ]

    new_stars = sum(
        a["new_stars"] for a in ours
    )

    if len(triples) >= 2:

        return (
            f"🔥 {len(triples)} triples! "
            f"{own_name} adds {new_stars} "
            f"{plural(new_stars, 'star')}"
        )

    if len(triples) == 1:

        return (
            f"⭐ {triples[0]['player']} "
            f"delivers a triple!"
        )

    holds = [
        a for a in recent
        if a["side"] == "theirs"
        and a["stars"] < 3
    ]

    if holds:

        return (
            f"🛡️ {holds[-1]['defender']} "
            f"holds the opposition below three!"
        )

    if ours:

        return (
            f"{own_name} adds {new_stars} "
            f"{plural(new_stars, 'star')}"
        )

    return (
        f"{own_name} {own['stars']}–"
        f"{enemy['stars']} {enemy_name}"
    )


def statistics(team, attacks, allowance):

    used = len(attacks)

    triples = sum(
        a["stars"] == 3 for a in attacks
    )

    remaining = sum(
        max(0, allowance - len(m.get("attacks", [])))
        for m in team.get("members", [])
    )

    average = (
        sum(a["stars"] for a in attacks) / used
        if used else None
    )

    rate = (
        100 * triples / used
        if used else None
    )

    return {
        "used": used,
        "remaining": remaining,
        "triples": triples,
        "average": average,
        "rate": rate
    }


def build(embed, war, kind, clan_tag,
          event, cursor, detailed=True):

    # Preserve important reminders and final reports.

    if event == "end" and war.get("state") == "warEnded":
        try:
            report = live_feed.analyze(
                war, kind, clan_tag
            )
            return postwar_intelligence.enrich(
                embed.copy(), war, kind, report
            )
        except Exception:
            log.exception("Postwar intelligence failed")
            return embed

    if event in ("six-hour", "one-hour", "end"):
        return embed

    if war.get("state") != "inWar":
        return embed

    try:

        report = live_feed.analyze(
            war, kind, clan_tag
        )

        streak = analyze_context(report)

        own = report["own"]
        enemy = report["enemy"]

        recent = [
            a for a in report["attacks"]
            if a["order"] > cursor
        ]

        if not recent:
            return embed

        own_name = safe(own["name"])
        enemy_name = safe(enemy["name"])

        members = {
            m["tag"]: m
            for team in (own, enemy)
            for m in team.get("members", [])
        }

        allowance = war.get(
            "attacksPerMember",
            1 if kind.upper() == "CWL" else 2
        )

        a = statistics(
            own, report["ours"], allowance
        )

        b = statistics(
            enemy, report["theirs"], allowance
        )

        new_ours = [
            x for x in recent
            if x["side"] == "ours"
        ]

        new_theirs = [
            x for x in recent
            if x["side"] == "theirs"
        ]

        new_stars = sum(
            x["new_stars"] for x in new_ours
        )

        their_new = sum(
            x["new_stars"] for x in new_theirs
        )

        start_score = recent[0]["score_before"]
        end_score = recent[-1]["score_after"]

        result = discord.Embed(
            title=headline(
                report, recent, streak
            )[:256],
            description=(
                f"**{kind} | {own_name} "
                f"vs {enemy_name}**\n\n"
                f"{len(recent)} new "
                f"{plural(len(recent), 'attack')} "
                f"recorded. "
                f"{own_name} added {new_stars} "
                f"{plural(new_stars, 'star')}; "
                f"{enemy_name} added {their_new} "
                f"{plural(their_new, 'star')}.\n\n"
                f"**Score progression:** "
                f"{score_text(start_score)} "
                f"→ {score_text(end_score)}"
            ),
            color=0x39FF14,
            timestamp=embed.timestamp
        )

        def add(name, value):

            if not value:
                return

            if (
                len(result.fields) < 25
                and len(value) <= 1024
                and len(result) + len(name)
                    + len(value) <= 5700
            ):

                result.add_field(
                    name=name,
                    value=value,
                    inline=False
                )

        def attack_line(attack):

            player = safe(attack["player"])
            defender = safe(attack["defender"])

            stars = attack["stars"]
            new = attack["new_stars"]

            line = (
                f"**{player} vs {defender}**\n"
                f"{star_symbols(stars)} | "
                f"{attack['destructionPercentage']:.1f}% "
                f"| +{new} new "
                f"{plural(new, 'star')}"
            )

            attacker_th = members.get(
                attack.get("attackerTag"), {}
            ).get("townhallLevel")

            defender_th = members.get(
                attack.get("defenderTag"), {}
            ).get("townhallLevel")

            if attacker_th and defender_th:

                line += (
                    f"\nTH{attacker_th} "
                    f"vs TH{defender_th}"
                )

                if (
                    attack["side"] == "ours"
                    and attacker_th < defender_th
                    and stars == 3
                ):
                    line += " — Giant killer!"

            if detailed or attack["event"]:

                line += "\n" + attack_significance(
                    attack, own_name, enemy_name
                )

            else:

                line += (
                    f"\nScore: "
                    f"{score_text(attack['score_after'])}"
                )

            return line

        for heading, selected in (
            ("⚔️ Our offensive report", new_ours),
            ("🛡️ Opposition attacks", new_theirs)
        ):

            if not selected:
                continue

            limit = 8 if detailed else 5
            chosen = selected[-limit:]

            lines = []
            omitted = len(selected) - len(chosen)

            for attack in chosen:

                line = attack_line(attack)

                candidate = "\n\n".join(
                    lines + [line]
                )

                if len(candidate) > 900:
                    omitted += 1
                    continue

                lines.append(line)

            if omitted:
                lines.append(
                    f"{omitted} additional "
                    f"{plural(omitted, 'attack')} "
                    "included in the totals."
                )

            add(heading, "\n\n".join(lines))

        holds = [
            x for x in new_theirs
            if x["stars"] < 3
        ]

        if holds:

            lines = []

            for attack in holds[-5:]:

                lines.append(
                    f"**{safe(attack['defender'])}** "
                    f"held {safe(attack['player'])} "
                    f"to {attack['stars']} "
                    f"{plural(attack['stars'], 'star')}."
                )

            add(
                "🛡️ Defensive recognition",
                "\n".join(lines)[:1024]
            )

        if len(streak) >= 2 and any(
            x["stars"] == 3 for x in new_ours
        ):

            add(
                "🔥 Current perfect attack streak",
                (
                    f"{len(streak)} consecutive "
                    f"{own_name} triples!\n"
                    + ", ".join(
                        safe(p) for p in streak[-8:]
                    )
                )[:1024]
            )

        def metric(value, percent=False):

            if value is None:
                return "N/A"

            return (
                f"{value:.1f}%" if percent
                else f"{value:.2f}"
            )

        add(
            "📊 Battle comparison",
            (
                f"**{own_name}**\n"
                f"{own['stars']} stars | "
                f"{own.get('destructionPercentage', 0):.2f}%\n"
                f"Attacks used: {a['used']}/"
                f"{a['used'] + a['remaining']}\n"
                f"Triples: {a['triples']} "
                f"({metric(a['rate'], True)})"
                f"{war_messages.cleared(war, kind, clan_tag, 'own')}\n"
                f"Average stars: {metric(a['average'])}\n\n"
                f"**{enemy_name}**\n"
                f"{enemy['stars']} stars | "
                f"{enemy.get('destructionPercentage', 0):.2f}%\n"
                f"Attacks used: {b['used']}/"
                f"{b['used'] + b['remaining']}\n"
                f"Triples: {b['triples']} "
                f"({metric(b['rate'], True)})"
                f"{war_messages.cleared(war, kind, clan_tag, 'opponent')}\n"
                f"Average stars: {metric(b['average'])}"
            )
        )

        margin = own["stars"] - enemy["stars"]

        if margin > 0:

            outlook = (
                f"{own_name} leads by {margin} "
                f"{plural(margin, 'star')}."
            )

        elif margin < 0:

            outlook = (
                f"{own_name} trails by "
                f"{abs(margin)} "
                f"{plural(abs(margin), 'star')}."
            )

        else:

            outlook = (
                "Both clans are level on stars. "
                "Destruction is the tiebreaker."
                + war_messages.on_destruction(war, kind, clan_tag, safe)
            )

        if a["used"] == b["used"]:

            outlook += (
                " Both clans have used the same "
                "number of attacks."
            )

        elif a["used"] < b["used"]:

            difference = b["used"] - a["used"]

            outlook += (
                f" We have used {difference} "
                f"fewer {plural(difference, 'attack')}."
            )

        else:

            difference = a["used"] - b["used"]

            outlook += (
                f" The opposition has used "
                f"{difference} fewer "
                f"{plural(difference, 'attack')}."
            )

        outlook += (
            f"\n\nRemaining attacks: "
            f"**{a['remaining']} ours, "
            f"{b['remaining']} theirs.**"
        )

        add("🎙️ Battle outlook", outlook)

        for field in embed.fields:

            if field.name in (
                "Time remaining",
                "Time until war ends"
            ):

                add(field.name, field.value)
                break

        result.set_footer(
            text=(
                "BNSN | Detailed Battlefield Analysis"
                if detailed
                else "BNSN | Live Battlefield Coverage"
            )
        )


        # Include newly observed battlefield turning points.

        if event != "start":
            highlights = [
                e for e in battlefield.analyze(report)
                if e["order"] > cursor
            ]

            priority = {
                "Comeback": 0,
                "Offensive momentum": 1,
                "Triple streak": 2,
                "Revenge attack": 3,
                "Giant Slayer": 4,
                "Lead change": 5,
                "Equalizer": 6
            }

            highlights.sort(
                key=lambda e: (
                    priority.get(e["category"], 9),
                    -e["order"]
                )
            )

            chosen = highlights[:5 if detailed else 3]
            chosen.sort(key=lambda e: e["order"])

            lines = []

            for e in chosen:
                line = (
                    f"**{e['category']}** | "
                    f"{safe(e['message'])} "
                    f"({e['score'][0]}–{e['score'][1]})"
                )

                candidate = "\n\n".join(lines + [line])

                if len(candidate) <= 950:
                    lines.append(line)

            if lines:
                add(
                    "🔥 Battlefield turning points",
                    "\n\n".join(lines)
                )

        outlook = war_messages.tighten(
            battlefield.outlook(
                report, allowance, war["state"]
            ),
            war, kind, clan_tag
        )

        ours = outlook["ours"]
        theirs = outlook["theirs"]

        lines = [
            f"Maximum possible stars:",
            f"{own_name}: {ours['ceiling']}",
            f"{enemy_name}: {theirs['ceiling']}"
        ]

        if outlook.get("certain"):
            lines.append(
                f"\n🔒 **{safe(outlook['certain'][0])}**"
                f"\n{safe(outlook['certain'][1])}"
            )

        elif outlook["clinched"] == "ours":
            lines.append(
                "\n🔒 **Victory mathematically clinched!**"
                "\nAwaiting the official result."
            )

        elif outlook["clinched"] == "theirs":
            lines.append(
                "\nThe opposition has mathematically "
                "secured victory on stars."
            )

        elif ours["ceiling"] < theirs["stars"]:
            lines.append(
                "\nVictory on stars is no longer possible."
            )

        else:
            needed = outlook["stars_to_guarantee_win"]

            if ours["stars"] + needed <= ours["ceiling"]:
                lines.append(
                    f"\n{needed} additional stars would "
                    "guarantee victory."
                )
            else:
                lines.append(
                    "\nVictory depends on the opposition's "
                    "remaining results or destruction."
                )

        add(
            "📈 Competitive outlook",
            "\n".join(lines)
        )

        return result

    except Exception:

        log.exception(
            "Contextual reporting failed"
        )

        return embed
