"""Joint matchup analysis for current CWL rounds."""

import json
import sqlite3
from datetime import datetime, timezone
from contextlib import closing

import league_clinching as lc
import destruction_intelligence as di
import cwl_race_intelligence as race
import cwl_final_round as final_round


def options(a, b, ad, bd, da=None, db=None):
    """Conservative attainable point combinations."""
    result = set()

    for x in range(a[0], a[2] + 1):
        for y in range(b[0], b[2] + 1):
            if x > y:
                result.add((x + 10, y, "A"))
            elif y > x:
                result.add((x, y + 10, "B"))
            elif (
                da is not None and db is not None
                and da.get("floor", 0) > db["ceiling"] + 0.000001
            ):
                result.add((x + 10, y, "A"))
            elif (
                da is not None and db is not None
                and db.get("floor", 0) > da["ceiling"] + 0.000001
            ):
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


def bounds(base, matches, target, totals=None):
    own = next(m for m in matches if target in m[:2])
    other = [m for m in matches if m is not own]

    best = len(base)
    worst = 1
    cache = {}

    a, b = own[:2]

    tie_min = {}
    tie_max = {}

    for rival in base:
        tie_min[rival] = 0
        tie_max[rival] = 1

        if totals is not None:
            status = di.compare(
                totals[target], totals[rival]
            )

            if status.startswith("A SECURED"):
                tie_max[rival] = 0
            elif status.startswith("B SECURED"):
                tie_min[rival] = 1

    own_scores = set()

    for x, y, _ in own[2]:
        if target == a:
            score = base[a] + x
            rival = base[b] + y
        else:
            score = base[b] + y
            rival = base[a] + x

        own_scores.add((score, rival))

    opponent = b if target == a else a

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
                        int(cu > score or (cu == score and tie_min[c])) + int(dv > score or (dv == score and tie_min[d]))
                    )

                    maximum = max(
                        maximum,
                        int(cu > score or (cu == score and tie_max[c])) + int(dv > score or (dv == score and tie_max[d]))
                    )

                    if minimum == 0 and maximum == 2:
                        break

                low += minimum
                high += maximum

            cache[score] = (low, high)

        low, high = cache[score]

        best = min(
            best,
            1 + int(rival > score or (rival == score and tie_min[opponent])) + low
        )

        worst = max(
            worst,
            1 + int(rival > score or (rival == score and tie_max[opponent])) + high
        )

    return best, worst


def critical_thresholds(base, matches, target, names):
    scores = {tag: set() for tag in base}

    for a, b, outcomes in matches:
        for x, y, _ in outcomes:
            scores[a].add(base[a] + x)
            scores[b].add(base[b] + y)

    low = min(scores[target])
    high = max(scores[target])

    lines = [
        f"Our round-end league points: {low} - {high}"
    ]

    for rival in sorted(
        scores,
        key=lambda t: -max(scores[t])
    ):
        if rival == target:
            continue

        rmin = min(scores[rival])
        rmax = max(scores[rival])

        if rmax < low:
            status = "GUARANTEED BELOW US"
        elif rmin > high:
            status = "GUARANTEED ABOVE US"
        else:
            status = "POSITION MAY DEPEND ON RESULTS"

        lines.append(
            f"{names[rival]} | Points: "
            f"{rmin}-{rmax} | {status}"
        )

        if rmax < low or rmin > high:
            continue

        if low == high:
            lines.append(
                f"  Below us: {low-1} or fewer"
                f" | Tie: {low}"
                f" | Above us: {low+1} or more"
            )

            for a, b, outcomes in matches:
                if rival not in (a, b):
                    continue

                for outcome in ("WIN", "LOSS", "DRAW"):
                    possible = set()

                    for x, y, winner in outcomes:
                        side = "A" if rival == a else "B"

                        result = (
                            "DRAW" if winner == "DRAW"
                            else "WIN" if winner == side
                            else "LOSS"
                        )

                        if result == outcome:
                            points = x if rival == a else y
                            possible.add(
                                points - 10 * int(result == "WIN")
                            )

                    if not possible:
                        continue

                    threshold = (
                        low - base[rival]
                        - 10 * int(outcome == "WIN")
                    )

                    above = [
                        n for n in possible if n > threshold
                    ]

                    tie = threshold in possible

                    if above:
                        detail = (
                            f"Overtake from {min(above)} "
                            "battle stars"
                        )
                    else:
                        detail = "Cannot overtake on stars"

                    if tie:
                        detail += (
                            f"; league tie at "
                            f"{threshold} battle stars"
                        )

                    lines.append(
                        f"  {outcome}: {detail}"
                    )

        else:
            lines.append(
                f"  To guarantee finishing above us: "
                f"{high+1} league points"
            )
            lines.append(
                f"  League tie possible only within "
                f"our {low}-{high} point range"
            )

    return lines


def destruction_bounds(base, live):
    return {
        tag: {
            "current": base[tag] + live[tag]["current"],
            "floor": base[tag] + live[tag]["floor"],
            "ceiling": base[tag] + live[tag]["ceiling"]
        }
        for tag in base
    }


def destruction_report(target, names, totals):
    own = totals[target]

    lines = [
        "CUMULATIVE DESTRUCTION TIEBREAKERS",
        f"Our destruction range: "
        f"{own['floor']:.4f} - {own['ceiling']:.4f}"
    ]

    for rival in sorted(
        totals,
        key=lambda t: -totals[t]["ceiling"]
    ):
        if rival == target:
            continue

        other = totals[rival]
        status = di.compare(own, other)

        if status.startswith("A SECURED"):
            label = "OUR TIEBREAKER ADVANTAGE SECURED"
        elif status.startswith("B SECURED"):
            label = "RIVAL TIEBREAKER ADVANTAGE SECURED"
        else:
            label = "TIEBREAKER UNRESOLVED"

        lines.append(
            f"{names[rival]} | "
            f"Destruction: {other['floor']:.4f}"
            f"-{other['ceiling']:.4f} | {label}"
        )

    return lines


def collect(season=None, structured=None):
    now = datetime.now(timezone.utc)
    season = season or now.astimezone(lc.EASTERN).strftime("%Y-%m")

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
            db.execute("BEGIN")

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
                    destruction_base = dict.fromkeys(names, 0.0)
                    destruction_live = {}
                    destruction_valid = True
                    destruction_sizes = set()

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

                        destruction_sizes.add(size)

                        try:
                            da = di.assess(a, b, size, allowance)
                            dbv = di.assess(b, a, size, allowance)

                            if number < rnd:
                                destruction_base[at] += da["current"]
                                destruction_base[bt] += dbv["current"]
                            else:
                                if row["state"] == "warEnded":
                                    da["ceiling"] = da["current"]
                                    da["floor"] = da["current"]
                                    dbv["ceiling"] = dbv["current"]
                                    dbv["floor"] = dbv["current"]

                                destruction_live[at] = da
                                destruction_live[bt] = dbv

                        except Exception:
                            destruction_valid = False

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
                                datetime.now(timezone.utc)
                                - lc.time_value(row["observed_at"])
                            ).total_seconds()

                            if not 0 <= age <= 900:
                                raise ValueError(
                                    f"Invalid observation age: "
                                    f"{row['war_tag']} | "
                                    f"{age:.1f} seconds"
                                )

                            if lc.time_value(row["end_time"]) <= now:
                                raise ValueError("Awaiting final result")

                            outcomes = options(
                                av, bv, ad, bd,
                                destruction_live.get(at),
                                destruction_live.get(bt)
                            )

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

                    totals = None

                    if (
                        destruction_valid
                        and len(destruction_sizes) == 1
                        and set(destruction_live) == set(names)
                    ):
                        totals = destruction_bounds(
                            destruction_base,
                            destruction_live
                        )

                    out("Round:", rnd)

                    for tag in tracked:
                        name = race.CLANS[tag][0]
                        info = race.rule_provider.resolve(season, tag, len(names))
                        rules = info["rules"]
                        if rules is None:
                            out(name, "QUALIFICATION WITHHELD:", info.get("reason"))
                            continue
                        league = info["league"]
                        target = rules["promotion_slots"] or 1

                        lo, hi = bounds(base, matches, tag, totals)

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

                        if totals is not None:
                            for line in destruction_report(
                                tag, names, totals
                            ):
                                out(line)
                        else:
                            out(
                                "WARNING: Cumulative destruction "
                                "analysis unavailable."
                            )

                        out()

                        if rnd == len(raw["rounds"]):

                            if final_round.validate_schedule(
                                raw, rows, rnd
                            ):


                                if structured is not None:

                                    if tag in structured:
                                        raise ValueError(
                                            "Duplicate tracked clan group"
                                        )

                                    result = final_round.analyze(
                                        base, matches, tag, totals
                                    )

                                    promotion = rules["promotion_slots"]
                                    demotion = rules["relegation_slots"]

                                    objectives = {
                                        "first_place": 1,
                                        "promotion": (
                                            None if not promotion
                                            else promotion
                                        ),
                                        "relegation_safety": (
                                            len(names)-demotion
                                            if demotion else None
                                        )
                                    }

                                    summaries = {}

                                    for key, places in objectives.items():

                                        if places is None:

                                            summaries[key] = {
                                                "status": "NOT_APPLICABLE"
                                            }

                                            continue

                                        possible, guaranteed = (
                                            final_round.thresholds(
                                                result["unconditional"],
                                                places
                                            )
                                        )

                                        win_possible, win_guaranteed = (
                                            final_round.thresholds(
                                                result["conditional_win"],
                                                places
                                            )
                                        )

                                        status = (
                                            "CLINCHED" if hi <= places
                                            else "ELIMINATED" if lo > places
                                            else "CONTENDING"
                                        )

                                        summaries[key] = {
                                            "status": status,
                                            "qualifying_places": places,
                                            "minimum_battle_not_excluded": (
                                                possible
                                            ),
                                            "guaranteed_battle_target": (
                                                guaranteed
                                            ),
                                            "minimum_battle_assuming_win": (
                                                win_possible
                                            ),
                                            "guaranteed_battle_assuming_win": (
                                                win_guaranteed
                                            )
                                        }

                                    structured[tag] = {
                                        "engine_version": final_round.VERSION,
                                        "season": season,
                                        "group_id": group["group_id"],
                                        "database": str(path),
                                        "clan_tag": tag,
                                        "clan_name": name,
                                        "league": league,
                                        "league_rules": info,
                                        "round": rnd,
                                        "group_size": len(names),
                                        "season_finalized": all(
                                            r["state"] == "warEnded"
                                            for r in rows
                                        ),
                                        "best_rank_bound": lo,
                                        "worst_rank_bound": hi,
                                        "secured_finishing_rank": (
                                            lo if lo == hi else None
                                        ),
                                        "destruction_bounds_available": (
                                            totals is not None
                                        ),
                                        "destruction_bounds": totals,
                                        "objectives": summaries,
                                        "names": names,
                                        "analysis": result,
                                        "source_evidence": {
                                            "group_observed_at": (
                                                group["observed_at"]
                                            ),
                                            "wars": [
                                                {
                                                    "war_tag": r["war_tag"],
                                                    "state": r["state"],
                                                    "round": r["round_number"],
                                                    "observed_at": r["observed_at"],
                                                    "end_time": r["end_time"]
                                                }
                                                for r in rows
                                            ]
                                        }
                                    }

                                for line in final_round.render(
                                    base, matches, tag, totals,
                                    names, target
                                ):

                                    out(line)

                            else:

                                out(
                                    "WARNING: Final-round targets "
                                    "withheld: schedule verification failed."
                                )

                            out()

                        out("CRITICAL STAR THRESHOLDS")

                        for line in critical_thresholds(
                            base, matches, tag, names
                        ):
                            out(line)

                        out()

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
                                    base, scenario, tag, totals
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

                    if structured is not None:
                        raise

    out()
    out("===== ROUND-END SCENARIOS COMPLETE =====")

    return "\n".join(lines)


if __name__ == "__main__":
    print(collect())
