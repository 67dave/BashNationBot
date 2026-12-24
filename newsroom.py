import json
import logging
import sqlite3

from pathlib import Path
from datetime import datetime, timezone

DB = Path(__file__).resolve().parent / "data" / "clan.db"

log = logging.getLogger("newsroom")


def now():
    return datetime.now(timezone.utc).isoformat()


def initialize():

    with sqlite3.connect(DB, timeout=10) as db:

        db.executescript("""
            CREATE TABLE IF NOT EXISTS newsroom_stories (
                war_id TEXT NOT NULL,
                story_key TEXT NOT NULL,
                category TEXT NOT NULL,
                priority INTEGER NOT NULL,
                headline TEXT NOT NULL,
                narrative TEXT NOT NULL,
                evidence_json TEXT NOT NULL,
                discovered_at TEXT NOT NULL,
                PRIMARY KEY (war_id, story_key)
            );

            CREATE INDEX IF NOT EXISTS idx_newsroom_recent
            ON newsroom_stories(discovered_at);
        """)


def plural(count, word):
    return word if count == 1 else word + "s"


def discover(war, kind, clan_tag):

    own = war["clan"]
    enemy = war["opponent"]

    if own["tag"] != clan_tag:
        own, enemy = enemy, own

    if own["tag"] != clan_tag:
        raise ValueError("Clan orientation mismatch.")

    if war["state"] not in ("inWar", "warEnded"):
        return []

    stories = []
    attacks = []
    names = {}

    scores = {"ours": 0, "theirs": 0}
    used = {"ours": 0, "theirs": 0}
    best = {"ours": {}, "theirs": {}}

    own_name = own["name"]
    enemy_name = enemy["name"]

    def add(key, category, priority,
            headline, narrative, evidence):

        stories.append({
            "key": key,
            "category": category,
            "priority": priority,
            "headline": headline,
            "narrative": narrative,
            "evidence": evidence
        })

    for side in (own, enemy):

        for member in side.get("members", []):

            names[member["tag"]] = member["name"]

    for label, side in (
        ("ours", own), ("theirs", enemy)
    ):

        for member in side.get("members", []):

            for attack in member.get("attacks", []):

                attacks.append({
                    **attack,
                    "side": label,
                    "player": member["name"]
                })

    attacks.sort(key=lambda a: a["order"])

    orders = [a["order"] for a in attacks]

    if orders != list(range(1, len(attacks) + 1)):
        raise ValueError("Incomplete attack history.")

    previous_leader = None
    our_streak = []
    lowest_margin = 0
    comeback_reported = False

    for attack in attacks:

        side = attack["side"]
        order = attack["order"]
        stars = attack["stars"]
        target = attack["defenderTag"]
        player = attack["player"]

        defender = names.get(target)

        previous = best[side].get(target, 0)
        new_stars = max(0, stars - previous)

        before = (
            scores["ours"], scores["theirs"]
        )

        best[side][target] = max(previous, stars)

        scores[side] += new_stars
        used[side] += 1

        after = (
            scores["ours"], scores["theirs"]
        )

        margin = after[0] - after[1]

        lowest_margin = min(
            lowest_margin, margin
        )

        evidence = {
            "order": order,
            "player": player,
            "defender": defender,
            "side": side,
            "stars": stars,
            "new_stars": new_stars,
            "score_before": before,
            "score_after": after
        }

        if side == "ours":

            if stars == 3:

                our_streak.append(player)

                add(
                    f"triple-{order}",
                    "perfect_attack",
                    60,
                    f"{player} delivers perfection!",
                    (
                        f"{player} delivered a perfect attack, "
                        f"adding {new_stars} new "
                        f"{plural(new_stars, 'star')} "
                        f"to the scoreboard."
                    ),
                    evidence
                )

                if len(our_streak) >= 2:

                    count = len(our_streak)

                    add(
                        f"streak-{order}",
                        "perfect_run",
                        75 + min(count, 10),
                        f"{own_name} finds its rhythm!",
                        (
                            f"{own_name} recorded {count} "
                            f"consecutive perfect attacks "
                            f"from {', '.join(our_streak)}."
                        ),
                        {
                            **evidence,
                            "streak": count,
                            "players": our_streak.copy()
                        }
                    )

            else:

                our_streak = []

                if new_stars:

                    add(
                        f"contribution-{order}",
                        "scoring_contribution",
                        45,
                        f"{player} adds to the scoreboard",
                        (
                            f"{player} earned "
                            f"{new_stars} additional "
                            f"{plural(new_stars, 'star')} "
                            f"for {own_name}."
                        ),
                        evidence
                    )

        elif stars < 3 and defender:

            add(
                f"hold-{order}",
                "defensive_hold",
                55,
                f"Strong defense from {defender}!",
                (
                    f"{defender}'s base held an attack "
                    f"from {enemy_name} to "
                    f"{stars} {plural(stars, 'star')}."
                ),
                evidence
            )

        leader = (
            "ours" if margin > 0 else
            "theirs" if margin < 0 else None
        )

        if (
            leader
            and previous_leader
            and leader != previous_leader
        ):

            leading_name = (
                own_name if leader == "ours"
                else enemy_name
            )

            add(
                f"lead-{order}",
                "lead_change",
                95,
                f"{leading_name} takes the star lead!",
                (
                    f"{player}'s attack changed the star "
                    f"lead. The scoreboard moved from "
                    f"{before[0]}-{before[1]} to "
                    f"{after[0]}-{after[1]}, "
                    f"with {own_name}'s score listed first."
                ),
                evidence
            )

        if leader:
            previous_leader = leader

        if (
            margin > 0
            and lowest_margin < 0
            and not comeback_reported
        ):

            comeback_reported = True

            add(
                f"comeback-{order}",
                "comeback",
                100,
                f"{own_name} fights back!",
                (
                    f"After trailing by as many as "
                    f"{abs(lowest_margin)} stars, "
                    f"{own_name} moved ahead "
                    f"{after[0]}-{after[1]}."
                ),
                {
                    **evidence,
                    "largest_deficit": abs(lowest_margin)
                }
            )

    if (
        scores["ours"] != own.get("stars", 0)
        or scores["theirs"] != enemy.get("stars", 0)
    ):

        raise ValueError(
            "Reconstructed scores do not match API scores."
        )

    allowance = war.get(
        "attacksPerMember",
        1 if kind == "CWL" else 2
    )

    remaining = max(
        0,
        len(own.get("members", [])) * allowance
        - used["ours"]
    )

    enemy_remaining = max(
        0,
        len(enemy.get("members", [])) * allowance
        - used["theirs"]
    )

    if war["state"] == "inWar":

        add(
            f"snapshot-{len(attacks)}",
            "battle_status",
            40,
            "Battlefield scoreboard",
            (
                f"The current score is "
                f"{own_name} {scores['ours']}, "
                f"{enemy_name} {scores['theirs']}. "
                f"{own_name} has {remaining} "
                f"{plural(remaining, 'attack')} remaining; "
                f"{enemy_name} has {enemy_remaining}."
            ),
            {
                "scores": scores,
                "attacks_used": used,
                "our_remaining": remaining,
                "enemy_remaining": enemy_remaining
            }
        )

    else:

        ours = (
            own.get("stars", 0),
            own.get("destructionPercentage", 0)
        )

        theirs = (
            enemy.get("stars", 0),
            enemy.get("destructionPercentage", 0)
        )

        result = (
            "Victory" if ours > theirs else
            "Defeat" if ours < theirs else "Draw"
        )

        add(
            "final-result",
            "battle_result",
            120,
            f"{result} | Battle complete",
            (
                f"{own_name} finished with "
                f"{ours[0]} stars and {ours[1]:.1f}% "
                f"destruction against {enemy_name}'s "
                f"{theirs[0]} stars and {theirs[1]:.1f}%."
            ),
            {
                "result": result,
                "ours": ours,
                "theirs": theirs
            }
        )

    # Proven results and bases cleared, from the shared war engine.
    try:
        import newsroom_outcome
        stories = newsroom_outcome.improve(stories, war, kind, clan_tag)
    except Exception as exc:
        log.warning("War outcome stories skipped: %s", exc)

    return stories


def archive(war_id, stories):

    initialize()

    with sqlite3.connect(DB, timeout=10) as db:

        before = db.total_changes

        for story in stories:

            db.execute("""
                INSERT OR IGNORE INTO newsroom_stories
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                war_id,
                story["key"],
                story["category"],
                story["priority"],
                story["headline"],
                story["narrative"],
                json.dumps(
                    story["evidence"],
                    ensure_ascii=False
                ),
                now()
            ))

        return db.total_changes - before


def scan(war_id, war, kind, clan_tag):

    try:

        stories = discover(war, kind, clan_tag)
        added = archive(war_id, stories)

        if added:
            log.info(
                "Newsroom: %s new stories for %s",
                added, war_id
            )

        return added

    except Exception as exc:

        log.warning("Newsroom scan skipped: %s", exc)

        return 0


if __name__ == "__main__":

    import commentary

    tag = "#YOURCLANTAG"

    record = commentary.current_war(tag)

    if not record:
        raise SystemExit("No current war available.")

    war_id, war, kind = record

    stories = discover(war, kind, tag)

    print("BASH NATION | NEWSROOM")
    print("=" * 50)

    for story in sorted(
        stories,
        key=lambda s: -s["priority"]
    ):

        print(
            f"\n[{story['category']}] "
            f"{story['headline']}"
        )

        print(story["narrative"])

    print("\nStories discovered:", len(stories))

    print(
        "New stories archived:",
        archive(war_id, stories)
    )
