import json
import math
import sqlite3

from fractions import Fraction
from pathlib import Path
from collections import defaultdict

DB_PATH = Path(__file__).resolve().parent / "data" / "clan.db"
OUTCOME_SCHEMA_VERSION = 1
DESTRUCTION_TOLERANCE = 0.011


def plural(count, singular, multiple=None):
    return singular if count == 1 else (
        multiple or singular + "s"
    )


def _valid_pct(value):
    return (
        type(value) in (int, float)
        and math.isfinite(value)
        and 0 <= value <= 100
    )


def _order_sort_key(attack):
    order = attack.get("order")
    if type(order) is int:
        return (0, order, "")
    if type(order) is float and math.isfinite(order):
        return (1, order, "")
    return (2, 0, str(order))


def _resolve_war_type(war, war_type=None):
    if war_type is not None:
        if not isinstance(war_type, str):
            raise ValueError("Invalid war type.")
        normalized = war_type.upper()
        if normalized not in ("REGULAR", "CWL"):
            raise ValueError("Invalid war type.")
        return normalized
    allowance = war.get("attacksPerMember")
    return (
        "CWL"
        if type(allowance) is int and allowance == 1
        else "REGULAR"
    )


def _compare(left, right):
    return (left > right) - (left < right)


def _display_bound(value, size):
    return {
        "stars": value[0],
        "destruction_percentage": (
            float(value[1] / size) if size else 0.0
        ),
        "destruction_sum_exact": str(value[1])
    }


def _can_change(lo, hi, other_lo, other_hi):
    if lo == hi:
        return False
    if lo > other_hi or hi < other_lo:
        return False
    if _compare(lo, other_lo) != _compare(hi, other_lo):
        return True
    return None


def _mathematical_bounds(
    timeline, own_tag, enemy_tag, team_size, state,
    own_slots, enemy_slots
):
    if type(team_size) is not int or team_size <= 0:
        return None
    pairs = {}
    for tag, key in ((own_tag, "own"), (enemy_tag, "opponent")):
        best = {}
        for attack in timeline:
            if attack.get("attacker_clan", attack.get("side")) != tag:
                continue
            defender = attack.get("defender_tag")
            score = (
                attack["stars"],
                Fraction(str(attack.get("destruction", 0) or 0))
            )
            best[defender] = max(
                best.get(defender, (0, Fraction(0))), score
            )
        scores = list(best.values()) + [
            (0, Fraction(0))
        ] * max(0, team_size - len(best))
        lower = (
            sum(x[0] for x in scores),
            sum((x[1] for x in scores), Fraction(0))
        )
        slots = 0 if state == "warEnded" else max(
            0, own_slots if key == "own" else enemy_slots
        )
        gains = sorted(
            [
                (3 - x[0], Fraction(100) - x[1])
                for x in scores
            ],
            reverse=True
        )[:slots]
        upper = (
            lower[0] + sum(x[0] for x in gains),
            lower[1] + sum((x[1] for x in gains), Fraction(0))
        )
        pairs[key] = (lower, upper)
    own_lower, own_upper = pairs["own"]
    enemy_lower, enemy_upper = pairs["opponent"]
    return {
        "own_lower": _display_bound(own_lower, team_size),
        "own_upper": _display_bound(own_upper, team_size),
        "opponent_lower": _display_bound(enemy_lower, team_size),
        "opponent_upper": _display_bound(enemy_upper, team_size),
        "victory_secured": own_lower > enemy_upper,
        "loss_unavoidable": own_upper < enemy_lower,
        "draw_secured": (
            own_lower == own_upper
            == enemy_lower == enemy_upper
        ),
        "own_remaining_attacks_can_change_outcome": _can_change(
            own_lower, own_upper, enemy_lower, enemy_upper
        ),
        "opponent_remaining_attacks_can_change_outcome": _can_change(
            enemy_lower, enemy_upper, own_lower, own_upper
        ),
        "final_result": (
            {1: "victory", 0: "draw", -1: "defeat"}[
                _compare(own_lower, enemy_lower)
            ]
            if state == "warEnded" else None
        )
    }


def analyze(war, clan_tag, war_type=None):

    if not isinstance(war, dict):
        raise ValueError("Invalid war payload.")

    clan = war.get("clan")
    enemy = war.get("opponent")
    if not isinstance(clan, dict) or not isinstance(enemy, dict):
        raise ValueError("Clan is not in this war.")

    if enemy.get("tag") == clan_tag:
        clan, enemy = enemy, clan

    if clan.get("tag") != clan_tag:
        raise ValueError("Clan is not in this war.")

    own_tag = clan["tag"]
    enemy_tag = enemy.get("tag")
    if not isinstance(enemy_tag, str) or not enemy_tag or enemy_tag == own_tag:
        raise ValueError("Invalid war sides.")

    war_state = war.get("state")
    resolved_war_type = _resolve_war_type(war, war_type)

    raw_team_size = war.get("teamSize")
    team_size_valid = (
        type(raw_team_size) is int and 1 <= raw_team_size <= 50
    )
    team_size = raw_team_size if team_size_valid else 0

    raw_allowance = war.get("attacksPerMember")
    if (
        raw_allowance is None
        and war_type is not None
        and resolved_war_type == "CWL"
    ):
        # The game leaves this field out of CWL wars: one attack each.
        raw_allowance = 1
    expected_allowance = 1 if resolved_war_type == "CWL" else 2
    allowance_valid = (
        type(raw_allowance) is int
        and raw_allowance == expected_allowance
    )
    allowance = raw_allowance if allowance_valid else expected_allowance

    roster = {}
    roster_tags = {}
    roster_valid = {}
    for side_key, side in (("own", clan), ("opponent", enemy)):
        members = side.get("members")
        valid = isinstance(members, list)
        tags = []
        if valid:
            for member in members:
                if (
                    not isinstance(member, dict)
                    or not isinstance(member.get("tag"), str)
                    or not member["tag"]
                ):
                    valid = False
                    break
                tags.append(member["tag"])
        roster[side_key] = members if isinstance(members, list) else []
        roster_tags[side_key] = set(tags)
        roster_valid[side_key] = (
            valid
            and team_size_valid
            and len(tags) == team_size
            and len(set(tags)) == len(tags)
        )
    roster_overlap = bool(roster_tags["own"] & roster_tags["opponent"])

    names = {}
    for side_key in ("own", "opponent"):
        for member in roster[side_key]:
            if isinstance(member, dict) and isinstance(member.get("tag"), str):
                member_tag = member["tag"]
                name = member.get("name", member_tag)
                names[member_tag] = name if isinstance(name, str) else member_tag

    attacks = []
    side_attack_evidence_valid = {"own": True, "opponent": True}
    for side_key, side in (("own", clan), ("opponent", enemy)):
        target_tags = roster_tags[
            "opponent" if side_key == "own" else "own"
        ]
        for member in roster[side_key]:
            if not isinstance(member, dict):
                continue
            member_tag = member.get("tag")
            member_label = member_tag if isinstance(member_tag, str) else None
            member_attacks = member.get("attacks", [])
            if not isinstance(member_attacks, list):
                side_attack_evidence_valid[side_key] = False
                continue
            if allowance_valid and len(member_attacks) > allowance:
                side_attack_evidence_valid[side_key] = False
            for attack in member_attacks:
                if not isinstance(attack, dict):
                    side_attack_evidence_valid[side_key] = False
                    continue
                order = attack.get("order")
                if not (type(order) is int and order >= 1):
                    side_attack_evidence_valid[side_key] = False
                attacker_tag = attack.get("attackerTag")
                if not (
                    isinstance(attacker_tag, str)
                    and attacker_tag == member_tag
                ):
                    side_attack_evidence_valid[side_key] = False
                defender_tag = attack.get("defenderTag")
                if not (
                    isinstance(defender_tag, str)
                    and defender_tag in target_tags
                ):
                    side_attack_evidence_valid[side_key] = False
                stars_raw = attack.get("stars")
                if type(stars_raw) is int and 0 <= stars_raw <= 3:
                    stars = stars_raw
                else:
                    stars = 0
                    side_attack_evidence_valid[side_key] = False
                destruction_raw = attack.get("destructionPercentage")
                if _valid_pct(destruction_raw):
                    destruction = destruction_raw
                else:
                    destruction = 0
                    side_attack_evidence_valid[side_key] = False
                if (stars == 3) != (destruction == 100):
                    side_attack_evidence_valid[side_key] = False
                duration_raw = attack.get("duration")
                if duration_raw is not None and not (
                    type(duration_raw) is int and 0 <= duration_raw <= 600
                ):
                    side_attack_evidence_valid[side_key] = False
                attacks.append({
                    **attack,
                    "side": side["tag"],
                    "player": names.get(member_label, member_label),
                    "order": order,
                    "stars": stars,
                    "destructionPercentage": destruction,
                    "attackerTag": (
                        attacker_tag if isinstance(attacker_tag, str)
                        else None
                    ),
                    "defenderTag": (
                        defender_tag if isinstance(defender_tag, str)
                        else None
                    )
                })

    attacks.sort(key=_order_sort_key)

    best = {}
    best_destruction = {}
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

    cleared_bases = {own_tag: set(), enemy_tag: set()}
    attacked_bases = {own_tag: set(), enemy_tag: set()}
    first_clear_triples = {own_tag: 0, enemy_tag: 0}
    repeat_triples = {own_tag: 0, enemy_tag: 0}

    for attack in attacks:

        side = attack["side"]
        target = attack.get("defenderTag")
        stars = attack["stars"]
        destruction = attack.get(
            "destructionPercentage", 0
        )

        key = (side, target)
        previous_best = best.get(key, 0)

        new_stars = max(0, stars - previous_best)

        best[key] = max(stars, previous_best)
        score_tuple = (stars, Fraction(str(destruction)))
        if score_tuple > best_destruction.get(
            key, (0, Fraction(0))
        ):
            best_destruction[key] = score_tuple
        scores[side] += new_stars

        attacked_bases[side].add(target)
        first_clear_triple = False
        repeat_triple = False

        s = stats[side]
        s["attacks"] += 1
        s["stars"] += stars
        s["new_stars"] += new_stars
        s["destruction"] += destruction

        if stars == 3:
            s["triples"] += 1
            triple_streaks[side] += 1
            if target in cleared_bases[side]:
                repeat_triple = True
                repeat_triples[side] += 1
            else:
                first_clear_triple = True
                cleared_bases[side].add(target)
                first_clear_triples[side] += 1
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
            "attacker_clan": side,
            "player": attack["player"],
            "player_tag": attack.get("attackerTag"),
            "attacker_tag": attack.get("attackerTag"),
            "defender": names.get(target, target),
            "defender_tag": target,
            "stars": stars,
            "destruction": destruction,
            "previous_best": previous_best,
            "new_stars": new_stars,
            "first_clear_triple": first_clear_triple,
            "repeat_triple": repeat_triple,
            "triple_kind": (
                "first_clear" if first_clear_triple
                else "repeat" if repeat_triple
                else None
            ),
            "our_score": scores[own_tag],
            "enemy_score": scores[enemy_tag],
            "events": events
        }

        timeline.append(record)

        if events:
            highlights.append(record)

        previous_leader = leader

    orders = [a["order"] for a in attacks]

    order_sequence_verified = (
        all(type(order) is int and order >= 1 for order in orders)
        and orders == list(range(1, len(orders) + 1))
    )
    complete_orders = order_sequence_verified

    best_destruction_sums = {}
    for tag in (own_tag, enemy_tag):
        best_destruction_sums[tag] = sum(
            (
                value[1]
                for (side_tag, _), value in best_destruction.items()
                if side_tag == tag
            ),
            Fraction(0)
        )

    def team_report(side_key, side):

        tag = side["tag"]
        s = dict(stats[tag])

        used = s["attacks"]

        if team_size_valid and allowance_valid:
            allowed = team_size * allowance
            remaining = (
                0 if war_state == "warEnded"
                else max(0, allowed - used)
            )
        else:
            allowed = None
            remaining = None

        current_raw = side.get("stars")
        score_present = type(current_raw) is int
        current = current_raw if score_present else 0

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
            current + sum(improvements[:remaining or 0])
        )

        reported_attacks = side.get("attacks")
        attack_count_verified = (
            reported_attacks == used
            if type(reported_attacks) is int else None
        )
        score_reconciled = score_present and current == scores[tag]
        destruction_raw = side.get("destructionPercentage")
        destruction_available = _valid_pct(destruction_raw)
        destruction_reconciled = (
            destruction_available
            and team_size_valid
            and abs(
                float(best_destruction_sums[tag]) / team_size
                - float(destruction_raw)
            ) <= DESTRUCTION_TOLERANCE
        )
        side_orders = [
            a["order"] for a in attacks if a["side"] == tag
        ]
        side_order_verified = (
            all(
                type(order) is int and order >= 1
                for order in side_orders
            )
            and len(set(side_orders)) == len(side_orders)
        )

        prefix = "OWN" if side_key == "own" else "OPPONENT"
        reasons = []
        if not roster_valid[side_key]:
            reasons.append(prefix + "_ROSTER_INCOMPLETE")
        if roster_overlap:
            reasons.append("ROSTER_OVERLAP")
        if not side_attack_evidence_valid[side_key]:
            reasons.append(prefix + "_ATTACK_EVIDENCE_INVALID")
        if not side_order_verified:
            reasons.append(prefix + "_ATTACK_ORDER_INVALID")
        if not score_present:
            reasons.append(prefix + "_SCORE_UNAVAILABLE")
        elif not score_reconciled:
            reasons.append(prefix + "_SCORE_MISMATCH")
        if not destruction_available:
            reasons.append(prefix + "_DESTRUCTION_UNAVAILABLE")
        elif not destruction_reconciled:
            reasons.append(prefix + "_DESTRUCTION_MISMATCH")
        if attack_count_verified is None:
            reasons.append(prefix + "_ATTACK_COUNT_UNAVAILABLE")
        elif attack_count_verified is False:
            reasons.append(prefix + "_ATTACK_COUNT_MISMATCH")
        if not allowance_valid:
            reasons.append("ATTACK_ALLOWANCE_INVALID")
        if not complete_orders:
            reasons.append("ATTACK_ORDER_INCOMPLETE")

        side_evidence_complete = (
            not reasons
            and team_size_valid
            and allowance_valid
            and not roster_overlap
            and complete_orders
        )

        s.update({
            "tag": tag,
            "name": side.get("name"),
            "score": current,
            "score_present": score_present,
            "reconstructed_score": scores[tag],
            "destruction_percentage": (
                destruction_raw if destruction_available else None
            ),
            "remaining": remaining,
            "attack_allowance": allowed,
            "maximum_possible_stars": upper_bound,
            "longest_triple_streak": longest_streaks[tag],
            "war_size": raw_team_size if team_size_valid else None,
            "total_three_star_attacks": s["triples"],
            "first_clear_triples": first_clear_triples[tag],
            "repeat_triples": repeat_triples[tag],
            "unique_bases_cleared": len(cleared_bases[tag]),
            "unique_bases_attacked": len(attacked_bases[tag]),
            "score_reconciled": score_reconciled,
            "destruction_reconciled": destruction_reconciled,
            "roster_complete": roster_valid[side_key],
            "attack_evidence_valid": side_attack_evidence_valid[
                side_key
            ],
            "attack_count_reported": (
                reported_attacks
                if type(reported_attacks) is int else None
            ),
            "attack_count_verified": attack_count_verified,
            "evidence_completeness": (
                "COMPLETE" if side_evidence_complete
                else "INCOMPLETE"
            ),
            "evidence_complete": side_evidence_complete,
            "evidence_reasons": reasons,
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

    own_report = team_report("own", clan)
    enemy_report = team_report("opponent", enemy)

    verified = (
        complete_orders
        and own_report["score_present"]
        and enemy_report["score_present"]
        and own_report["score"] == scores[own_tag]
        and enemy_report["score"] == scores[enemy_tag]
    )

    evidence_reasons = []
    if not team_size_valid:
        evidence_reasons.append("WAR_SIZE_INVALID")
    if not allowance_valid:
        evidence_reasons.append("ATTACK_ALLOWANCE_INVALID")
    if not complete_orders:
        evidence_reasons.append("ATTACK_ORDER_INCOMPLETE")
    if roster_overlap:
        evidence_reasons.append("ROSTER_OVERLAP")
    for report in (own_report, enemy_report):
        for reason in report["evidence_reasons"]:
            if reason not in evidence_reasons:
                evidence_reasons.append(reason)
    evidence_complete = not evidence_reasons

    mathematical_bounds = (
        _mathematical_bounds(
            timeline, own_tag, enemy_tag, team_size, war_state,
            own_report["remaining"], enemy_report["remaining"]
        )
        if evidence_complete else None
    )

    own_leader_score = (
        own_report["score"] if own_report["score_present"] else None
    )
    enemy_leader_score = (
        enemy_report["score"] if enemy_report["score_present"] else None
    )
    own_destruction = own_report.get("destruction_percentage")
    enemy_destruction = enemy_report.get("destruction_percentage")

    current_leader = None
    current_leader_tag = None
    lead_basis = "neither"
    leader_evidence = "UNAVAILABLE"

    if own_leader_score is not None and enemy_leader_score is not None:
        leader_evidence = (
            "RECONSTRUCTED_ATTACK_EVIDENCE"
            if evidence_complete else "REPORTED_SCOREBOARD"
        )
        if own_leader_score > enemy_leader_score:
            current_leader = "OWN"
            current_leader_tag = own_tag
            lead_basis = "stars"
        elif enemy_leader_score > own_leader_score:
            current_leader = "OPPONENT"
            current_leader_tag = enemy_tag
            lead_basis = "stars"
        else:
            if evidence_complete:
                own_tiebreak = best_destruction_sums[own_tag]
                enemy_tiebreak = best_destruction_sums[enemy_tag]
            elif (
                own_destruction is not None
                and enemy_destruction is not None
            ):
                own_tiebreak = Fraction(str(own_destruction))
                enemy_tiebreak = Fraction(str(enemy_destruction))
            else:
                own_tiebreak = None
                enemy_tiebreak = None
            if own_tiebreak is not None:
                if own_tiebreak > enemy_tiebreak:
                    current_leader = "OWN"
                    current_leader_tag = own_tag
                    lead_basis = "destruction"
                elif enemy_tiebreak > own_tiebreak:
                    current_leader = "OPPONENT"
                    current_leader_tag = enemy_tag
                    lead_basis = "destruction"

    final_result = None
    locked_outcome = None
    unknown_reason = None

    if not evidence_complete:
        outcome_state = "UNKNOWN"
        unknown_reason = (
            evidence_reasons[0]
            if evidence_reasons
            else "INCOMPLETE_ATTACK_EVIDENCE"
        )
    elif war_state == "warEnded":
        if (
            mathematical_bounds is not None
            and mathematical_bounds["final_result"] is not None
        ):
            final_code = mathematical_bounds["final_result"]
            final_result = {
                "victory": "WIN",
                "defeat": "LOSS",
                "draw": "DRAW"
            }[final_code]
            outcome_state = "FINAL_" + final_result
        else:
            outcome_state = "UNKNOWN"
            unknown_reason = "MATHEMATICAL_BOUNDS_UNAVAILABLE"
    elif war_state in ("inWar", "preparation"):
        if mathematical_bounds is None:
            outcome_state = "UNKNOWN"
            unknown_reason = "MATHEMATICAL_BOUNDS_UNAVAILABLE"
        elif mathematical_bounds["victory_secured"]:
            outcome_state = "WIN_LOCKED"
            locked_outcome = "WIN"
        elif mathematical_bounds["loss_unavoidable"]:
            outcome_state = "LOSS_LOCKED"
            locked_outcome = "LOSS"
        elif mathematical_bounds["draw_secured"]:
            outcome_state = "DRAW_LOCKED"
            locked_outcome = "DRAW"
        else:
            outcome_state = "OPEN"
    else:
        outcome_state = "UNKNOWN"
        unknown_reason = "UNKNOWN_WAR_STATE"

    is_final = outcome_state.startswith("FINAL_")
    is_locked = outcome_state in (
        "WIN_LOCKED", "LOSS_LOCKED", "DRAW_LOCKED"
    )

    supporting_evidence = None
    if is_locked:
        supporting_evidence = {
            "basis": "MATHEMATICAL_BOUNDS",
            "bounds": mathematical_bounds,
            "proof": {
                "WIN_LOCKED": (
                    "OWN_LOWER_EXCEEDS_OPPONENT_UPPER"
                ),
                "LOSS_LOCKED": (
                    "OPPONENT_LOWER_EXCEEDS_OWN_UPPER"
                ),
                "DRAW_LOCKED": (
                    "BOTH_SIDES_LOCKED_EQUAL"
                )
            }[outcome_state]
        }
    elif is_final:
        supporting_evidence = {
            "basis": "FINALIZED_SCORE",
            "bounds": mathematical_bounds,
            "result": final_result
        }

    sides = {}
    for key, tag, report in (
        ("own", own_tag, own_report),
        ("opponent", enemy_tag, enemy_report)
    ):
        sides[key] = {
            "clan_tag": tag,
            "war_size": raw_team_size if team_size_valid else None,
            "total_three_star_attacks": report[
                "total_three_star_attacks"
            ],
            "first_clear_triples": report[
                "first_clear_triples"
            ],
            "repeat_triples": report["repeat_triples"],
            "unique_bases_cleared": report[
                "unique_bases_cleared"
            ],
            "unique_bases_attacked": report[
                "unique_bases_attacked"
            ],
            "evidence_completeness": report[
                "evidence_completeness"
            ],
            "evidence_complete": report["evidence_complete"]
        }

    outcome_intelligence = {
        "schema_version": OUTCOME_SCHEMA_VERSION,
        "war_type": resolved_war_type,
        "war_state": war_state,
        "war_size": raw_team_size if team_size_valid else None,
        "state": outcome_state,
        "is_final": is_final,
        "is_locked": is_locked,
        "evidence_complete": evidence_complete,
        "evidence": {
            "status": (
                "COMPLETE" if evidence_complete
                else "INCOMPLETE"
            ),
            "attack_order_complete": complete_orders,
            "score_reconciled": (
                own_report["score_reconciled"]
                and enemy_report["score_reconciled"]
            ),
            "destruction_reconciled": (
                own_report["destruction_reconciled"]
                and enemy_report["destruction_reconciled"]
            ),
            "roster_complete": (
                roster_valid["own"]
                and roster_valid["opponent"]
                and not roster_overlap
            ),
            "attack_evidence_valid": (
                side_attack_evidence_valid["own"]
                and side_attack_evidence_valid["opponent"]
            ),
            "attack_counts_verified": (
                own_report["attack_count_verified"] is True
                and enemy_report["attack_count_verified"] is True
            ),
            "own_evidence_completeness": own_report[
                "evidence_completeness"
            ],
            "opponent_evidence_completeness": enemy_report[
                "evidence_completeness"
            ],
            "reasons": evidence_reasons
        },
        "current_leader": current_leader,
        "current_leader_clan_tag": current_leader_tag,
        "lead_basis": lead_basis,
        "leader_evidence": leader_evidence,
        "score": {
            "own": {
                "clan_tag": own_tag,
                "stars": (
                    own_report["score"]
                    if own_report["score_present"] else None
                ),
                "destruction_percentage": (
                    own_report["destruction_percentage"]
                )
            },
            "opponent": {
                "clan_tag": enemy_tag,
                "stars": (
                    enemy_report["score"]
                    if enemy_report["score_present"] else None
                ),
                "destruction_percentage": (
                    enemy_report["destruction_percentage"]
                )
            }
        },
        "sides": sides,
        "final_result": final_result,
        "locked_outcome": locked_outcome,
        "mathematical_bounds": mathematical_bounds,
        "supporting_evidence": supporting_evidence,
        "unknown_reason": unknown_reason
    }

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
        ),
        "outcome_intelligence": outcome_intelligence
    }


def war_outcome(war, clan_tag, war_type=None):
    return analyze(war, clan_tag, war_type=war_type)[
        "outcome_intelligence"
    ]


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
