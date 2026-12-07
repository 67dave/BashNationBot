"""Joint matchup analysis for current CWL rounds."""

import json
import sqlite3
from datetime import datetime, timezone
from contextlib import closing

import league_clinching as lc
import cwl_race_intelligence as race


def options(a, b, ad, bd):
    """Conservative attainable point combinations."""
    result = set()

    for x in range(a[0], a[2] + 1):
        for y in range(b[0], b[2] + 1):
            if x > y:
                result.add((x + 10, y, "A"))
            elif y > x:
                result.add((x, y + 10, "B"))
            elif a[1] == b[1] == 0:
                if ad > bd:
                    result.add((x + 10, y, "A"))
                elif bd > ad:
                    result.add((x, y + 10, "B"))
                else:
                    result.add((x, y, "DRAW"))
            else:
                # Unresolved destruction tiebreaker.
                result.update([
                    (x + 10, y, "A"),
                    (x, y + 10, "B"),
                    (x, y, "DRAW"),
                ])

    return result


def bounds(base, matches, target):
    own = next(m for m in matches if target in m[:2])
    other = [m for m in matches if m is not own]

    best = len(base)
    worst = 1
    cache = {}

    a, b = own[:2]

    own_scores = set()

    for x, y, _ in own[2]:
        if target == a:
            score = base[a] + x
            rival = base[b] + y
        else:
            score = base[b] + y
            rival = base[a] + x

        own_scores.add((score, rival))

    for score, rival in own_scores:

        if score not in cache:
            low = 0
            high = 0

            for c, d, outcomes in other:
                minimum = 2
                maximum = 0

                for u, v, _ in outcomes:
                    cu = base[c] + u
                    dv = base[d] + v

                    minimum = min(
                        minimum,
                        int(cu > score) + int(dv > score)
                    )

                    maximum = max(
                        maximum,
                        int(cu >= score) + int(dv >= score)
                    )

                    if minimum == 0 and maximum == 2:
                        break

                low += minimum
                high += maximum

            cache[score] = (low, high)

        low, high = cache[score]

        best = min(
            best,
            1 + int(rival > score) + low
        )

        worst = max(
            worst,
            1 + int(rival >= score) + high
        )

    return best, worst


def collect():
    now = datetime.now(timezone.utc)
    season = now.astimezone(lc.EASTERN).strftime("%Y-%m")

    lines = [
        "===== BNSN | ROUND-END SCENARIOS =====",
        "Joint matchup analysis; victory bonuses are exclusive.",
        "Unresolved destruction ties use conservative bounds.",
        "Rank ranges apply to this round, not season end.",
        "Possible outcomes may include unattainable score combinations.",
    ]

    def out(*args):
        lines.append(" ".join(map(str, args)))

    for path in lc.DATABASES:
        if not path.is_file():
            out("WARNING: Missing archive:", path.name)
            continue

        with closing(sqlite3.connect(
            path.as_uri() + "?mode=ro",
            uri=True, timeout=15
        )) as db:

            db.row_factory = sqlite3.Row

            groups = db.execute(
                """SELECT * FROM family_groups
                   WHERE substr(season,1,7)=?""",
                (season,)
            ).fetchall()

            for group in groups:
                raw = json.loads(group["raw_json"])

                names = {
                    c["tag"]: c["name"]
                    for c in raw["clans"]
                }

                tracked = [
                    t for t in names if t in race.CLANS
                ]

                if not tracked:
                    continue

                out()
                out("=" * 65)
                out("LEAGUE:", ", ".join(
                    names[t] for t in tracked
                ))

                try:
                    rows = db.execute(
                        """SELECT * FROM family_wars
                           WHERE group_id=?
                           AND substr(season,1,7)=?""",
                        (group["group_id"], season)
                    ).fetchall()

                    active = [
                        r["round_number"] for r in rows
                        if r["state"] == "inWar"
                    ]

                    completed = [
                        r["round_number"] for r in rows
                        if r["state"] == "warEnded"
                    ]

                    if not active and not completed:
                        raise ValueError("No started rounds")

                    rnd = max(active or completed)

                    expected = {
                        tag
                        for rr in raw["rounds"][:rnd]
                        for tag in rr.get("warTags", [])
                        if tag != "#0"
                    }

                    available = {
                        r["war_tag"] for r in rows
                        if r["round_number"] <= rnd
                    }

                    if expected != available:
                        raise ValueError("Incomplete round archive")

                    base = dict.fromkeys(names, 0)
                    matches = []
                    seen = set()
                    round_members = {}
                    seen_pairs = set()

                    for row in rows:

                        number = row["round_number"]

                        if number > rnd:
                            continue

                        war = json.loads(row["raw_json"])

                        a, b = war["clan"], war["opponent"]
                        at, bt = a["tag"], b["tag"]

                        if at == bt or at not in names or bt not in names:
                            raise ValueError("Invalid teams")

                        members = round_members.setdefault(
                            number, set()
                        )

                        if at in members or bt in members:
                            raise ValueError("Duplicate round matchup")

                        members.update((at, bt))

                        pair = frozenset((at, bt))

                        if pair in seen_pairs:
                            raise ValueError("Repeated opponents")

                        seen_pairs.add(pair)

                        if row["state"] != war["state"]:
                            raise ValueError("War state mismatch")

                        size = war["teamSize"]
                        allowance = war.get("attacksPerMember", 1)

                        av = lc.assess(a, b, size, allowance)
                        bv = lc.assess(b, a, size, allowance)

                        ad = a["destructionPercentage"]
                        bd = b["destructionPercentage"]

                        if row["state"] == "warEnded":
                            x = av[0] + 10 * int(
                                (av[0], ad) > (bv[0], bd)
                            )
                            y = bv[0] + 10 * int(
                                (bv[0], bd) > (av[0], ad)
                            )

                            winner = (
                                "A" if (av[0], ad) > (bv[0], bd)
                                else "B" if (bv[0], bd) > (av[0], ad)
                                else "DRAW"
                            )

                            if number < rnd:
                                base[at] += x
                                base[bt] += y
                                continue

                            outcomes = {(x, y, winner)}

                        elif row["state"] == "inWar":

                            if number != rnd:
                                raise ValueError(
                                    "Earlier round still unfinished"
                                )

                            age = (
                                now - lc.time_value(row["observed_at"])
                            ).total_seconds()

                            if not 0 <= age <= 900:
                                raise ValueError("Stale live observation")

                            if lc.time_value(row["end_time"]) <= now:
                                raise ValueError("Awaiting final result")

                            outcomes = options(av, bv, ad, bd)

                        else:
                            raise ValueError("Round not fully started")

                        if at in seen or bt in seen:
                            raise ValueError("Duplicate matchup")

                        seen.update((at, bt))
                        matches.append((at, bt, outcomes))

                    if seen != set(names):
                        raise ValueError("Incomplete current round")

                    for number in range(1, rnd + 1):
                        if round_members.get(number) != set(names):
                            raise ValueError("Incomplete earlier round")

                    out("Round:", rnd)

                    for tag in tracked:
                        name, league, target, _ = race.CLANS[tag]

                        lo, hi = bounds(base, matches, tag)

                        out()
                        out(name, "|", league)
                        out("Best round-end rank bound:", lo)
                        out("Worst round-end rank bound:", hi)

                        if hi <= target:
                            out("TARGET POSITION SECURED THIS ROUND")
                        elif lo > target:
                            out("TARGET POSITION UNREACHABLE THIS ROUND")
                        else:
                            out("TARGET POSITION STILL UNDECIDED")

                        out("RIVAL RESULT DEPENDENCIES")

                        for match in matches:

                            a, b, outcomes = match

                            if tag in (a, b):
                                continue

                            possible = {
                                item[2] for item in outcomes
                            }

                            if len(possible) < 2:
                                continue

                            for result in ("A", "B", "DRAW"):

                                filtered = {
                                    item for item in outcomes
                                    if item[2] == result
                                }

                                if not filtered:
                                    continue

                                scenario = [
                                    (a, b, filtered)
                                    if m is match else m
                                    for m in matches
                                ]

                                low, high = bounds(
                                    base, scenario, tag
                                )

                                label = (
                                    names[a] + " wins"
                                    if result == "A"
                                    else names[b] + " wins"
                                    if result == "B"
                                    else "Draw"
                                )

                                out(
                                    names[a], "vs", names[b],
                                    "|", label,
                                    "| Rank bounds:", low, "-", high
                                )

                except Exception as exc:
                    out("WARNING: Round analysis withheld:", str(exc))

    out()
    out("===== ROUND-END SCENARIOS COMPLETE =====")

    return "\n".join(lines)


if __name__ == "__main__":
    print(collect())
