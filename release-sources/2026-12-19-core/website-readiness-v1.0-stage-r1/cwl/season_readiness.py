"""Isolated readiness adapter: no rule/assignment writes or consumer grants."""
from dataclasses import replace, asdict
from pathlib import Path
import argparse
import json
import sqlite3
from contextlib import closing
from cwl_league_rules import get_rules, normalize_league, expected_transition
import cwl_rule_provider as provider
import cwl_finalized_standings as standings
from cwl_season_outcome import final_result, display

DECEMBER = "2026-12"
JANUARY = "2027-01"
VERSION = "1.1-stage"
FAMILY = {
    "#YOURCLANTAG": "BashNation",
    "#FAMILYCLAN_2": "Mad RaM",
    "#FAMILYCLAN_3": "I Hawks",
    "#FAMILYCLAN_4": "The Shadow Gate",
}

def january_preview(league, group_size):
    """Explicitly proposed continuation; never returned as verified production rules."""
    if type(group_size) is not int or group_size not in (6, 8):
        raise ValueError("Only ordinary six/eight-clan groups supported in preview")
    baseline = get_rules(DECEMBER, league, 8)
    # Standard position thresholds; shortened groups omit trailing positions.
    down = max(0, group_size - (8 - baseline.relegation_slots))
    proposed = replace(
        baseline, season=JANUARY, group_size=group_size,
        relegation_slots=down,
        relegation_target=baseline.relegation_target if down else None,
        evidence="December table carried forward for review; January rules not confirmed")
    return {
        "status": "PROPOSED_NOT_VERIFIED",
        "rules": asdict(proposed),
        "league_display_name": display(proposed.league),
        "promotion_target_display_name": display(proposed.promotion_target),
        "relegation_target_display_name": display(proposed.relegation_target),
        "suggested_primary_objective": "PROMOTION" if proposed.promotion_slots else "GROUP_FIRST",
        "safety_rank": proposed.safety_rank,
    }

def registry_assignments(path, season):
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=5)) as db:
        if db.execute("SELECT version FROM schema_migrations").fetchall() != [(1,)]:
            raise ValueError("Unsupported registry schema")
        return {tag: {"league": league, "status": status, "evidence_count": n}
                for tag, league, status, n in db.execute(
                    """SELECT a.clan_tag,a.league,a.status,
                    (SELECT count(*) FROM assignment_evidence e
                     WHERE e.season=a.season AND e.clan_tag=a.clan_tag)
                    FROM season_assignments a WHERE a.season=?""", (season,))
                if tag in FAMILY}

def report(root):
    standings.ROOT = root
    provider.DB = root / "data/cwl_rules/league_history.db"
    groups = standings.collect(DECEMBER)
    jan = registry_assignments(provider.DB, JANUARY)
    clans = []
    for tag, name in FAMILY.items():
        matches = [g for g in groups if any(r.get("tag")==tag for r in g.get("standings", []))]
        group = matches[0] if len(matches) == 1 else None
        info = provider.resolve(DECEMBER, tag, len(group["standings"])) if group else {}
        final = final_result(group, tag, info)
        assignment = jan.get(tag)
        confirmed = bool(assignment and assignment["status"]=="VERIFIED" and assignment["evidence_count"]>0)
        # A new-season group and current rule acceptance are still required even
        # when a season-specific assignment row exists.
        clans.append({
            "clan_tag": tag, "clan_name": name,
            "december_league": info.get("league"),
            "december_group_size": info.get("group_size"),
            "december_final": final,
            "january_assignment": assignment,
            "january_assignment_registry_verified": confirmed,
            "january_rule_status": "UNVERIFIED",
            "january_race_status": "UNVERIFIED",
            "january_rule_preview": [january_preview(final["next_league"], n) for n in (6,8)]
                if final["next_league"] else [],
        })
    return {"version": VERSION, "production_changes": False, "clans": clans}

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(report(a.root), indent=2, ensure_ascii=False, allow_nan=False))
