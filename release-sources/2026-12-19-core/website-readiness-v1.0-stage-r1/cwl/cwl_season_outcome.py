"""Additive final-season result adapter, using existing verified rule and standings engines."""
from dataclasses import asdict
from cwl_league_rules import get_rules, normalize_league, expected_transition

def display(league):
    if league is None:
        return None
    name = normalize_league(league)
    tier, _, rank = name.partition(" ")
    return tier + " League" + (" " + rank if rank else "")

def final_result(group, clan_tag, rule_info):
    result = {"final_rank": None, "outcome": "UNKNOWN", "next_league": None,
              "next_league_display_name": None, "basis": None}
    def unknown(reason):
        return dict(result, reason=reason)
    if not isinstance(group, dict) or group.get("valid") is not True:
        return unknown("Finalized standings unavailable or invalid")
    rows = group.get("standings", [])
    size = len(rows)
    if size not in (6, 8):
        return unknown("Unsupported group size")
    rounds = group.get("total_rounds")
    if (rounds != size - 1 or group.get("through_round") != rounds
        or group.get("latest_complete_round") != rounds
        or group.get("rounds_excluded") != []
        or group.get("expected_wars") != rounds * size // 2
        or group.get("finalized_wars") != group.get("expected_wars")
        or any(r.get("completed_wars") != rounds for r in rows)
        or len({r.get("tag") for r in rows}) != size):
        return unknown("Finalized round coverage incomplete")
    own = [r for r in rows if r.get("tag") == clan_tag]
    if len(own) != 1:
        return unknown("Clan absent or ambiguous")
    rank = own[0].get("rank")
    if type(rank) is not int or not 1 <= rank <= size:
        return unknown("Invalid final rank")
    if sum(r.get("rank") == rank for r in rows) != 1:
        return unknown("Final rank tied; authoritative tie resolution required")
    result["final_rank"] = rank
    if (rule_info.get("status") != "VERIFIED"
        or rule_info.get("season") != group.get("season")
        or rule_info.get("clan_tag") != clan_tag
        or rule_info.get("group_size") != size):
        return unknown("Season-specific league rules unavailable")
    try:
        rules = get_rules(group["season"], rule_info["league"], size)
        if asdict(rules) != rule_info.get("rules"):
            return unknown("Rule provider and rule table disagree")
        next_league = expected_transition(rules, rank, finalized=True)
    except (KeyError, TypeError, ValueError):
        return unknown("Rule resolution failed")
    return dict(result,
                outcome=("STAYED" if next_league == rules.league else
                         "PROMOTED" if next_league == rules.promotion_target else "RELEGATED"),
                next_league=next_league,
                next_league_display_name=display(next_league),
                basis="VERIFIED_SEASON_RULES_AND_FINALIZED_STANDINGS",
                next_league_observed=False)


def extend_summary(summary, season, tag):
    """Existing summary has already matched the archived group and source database."""
    if summary.get("clan_tag") != tag:
        raise ValueError("Clan scope mismatch")
    group = summary.get("finalized_round_standings")
    evidence = summary.get("source_evidence") or {}
    if (not isinstance(group, dict) or group.get("season") != season
        or not evidence.get("group_id") or not evidence.get("database")
        or group.get("group_id") != evidence.get("group_id")
        or group.get("source_database") != evidence.get("database")):
        group = None
    # Complete, independently validated archive is sufficient to report historical
    # final rank even when live qualification/event eligibility is unverified.
    final = final_result(group, tag, summary.get("league_rules") or {})
    return dict(summary, final_rank=final["final_rank"], outcome=final["outcome"],
                next_league=final["next_league"],
                next_league_display_name=final["next_league_display_name"],
                season_outcome=final)

def extend_payload(payload):
    """No mutation or substitution of existing live qualification fields."""
    if payload.get("schema_version") != 1 or payload.get("visibility") != "PRIVATE_BACKEND":
        raise ValueError("Unexpected Core summary contract")
    return dict(payload, clans={tag: extend_summary(summary, payload["season"], tag)
                                for tag, summary in payload["clans"].items()})
