"""Human-readable shared CWL qualification intelligence."""

import argparse
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import cwl_qualification_unified as unified
import cwl_final_round as fr

VERSION = "0.19N-D1"
EASTERN = ZoneInfo("America/New_York")

LABELS = {
    "first_place": "First place",
    "promotion": "Promotion",
    "relegation_safety": "Relegation safety"
}

def render(season=None):

    data = unified.collect(season)

    lines = [
        "===== BNSN UNIFIED QUALIFICATION INTELLIGENCE =====",
        f"Report version: {VERSION}",
        f"Provider version: {unified.VERSION}",
        "Generated: " + datetime.now(EASTERN).isoformat(),
        "Authority: Existing season-wide qualification engine.",
        "Advanced final-round calculations remain comparison intelligence.",
        "Possible targets are not proof of attainability.",
        "League rules use the configured season thresholds.",
        "All conditional victory targets assume our own war victory."
    ]

    def out(*args):
        lines.append(" ".join(map(str, args)))

    for c in data["clans"]:

        out()
        out("=" * 60)
        out(c["clan_name"], "|", c["league"])
        out("Clan tag:", c["clan_tag"])
        out("Season:", c["season"])

        if not c["data_valid"]:
            out("ANALYSIS WITHHELD: DATA UNVERIFIED")
            for issue in c.get("issues", []):
                out("REVIEW:", issue)
            continue

        out(
            "Competition status:",
            "FINALIZED" if c["season_finalized"]
            else "UNFINISHED"
        )

        if c["season_finalized"]:
            try:
                from cwl_season_results import lines_for
                for line in lines_for(c["clan_tag"], c["season"]):
                    out("FINAL RESULT:", line.strip())
            except Exception:
                out("WARNING: CWL final result unavailable.")

        out("Finalized CWL stars:", c["finalized_points"])
        out("Live battle stars:", c["live_battle_stars"])
        out("Secured live bonus stars:", c["secured_live_bonus"])
        out("Effective CWL stars:", c["effective_points"])
        out("Maximum CWL stars:", c["maximum_points"])

        out(
            "Finishing rank bounds:",
            c["best_rank_bound"], "-", c["worst_rank_bound"]
        )

        out("Secured finishing rank:", c["secured_finishing_rank"])

        for key, label in LABELS.items():
            out(label + ":", c[key]["status"])

        comparison = c["qualification_comparison"]

        out("Advanced comparison:", comparison["status"])

        new = c.get("final_round_intelligence")

        if new is None:
            out("Advanced analysis unavailable or withheld.")
            continue

        out(
            "Advanced rank bounds:",
            new["best_rank_bound"], "-",
            new["worst_rank_bound"]
        )

        out(
            "Destruction bounds available:",
            new["destruction_bounds_available"]
        )

        evidence = new["source_evidence"]

        out("Group observed:", evidence["group_observed_at"])
        out("Archived matchups:", len(evidence["wars"]))

        if comparison["status"] != "AGREEMENT":
            out("EDITORIAL REVIEW REQUIRED")
            out("Advanced conclusions are not authoritative.")

        if c["season_finalized"]:
            out("Competition completed.")
            out("No remaining battle-star targets.")
            continue

        analysis = new["analysis"]

        out()
        out("ADVANCED FINAL-ROUND SCORING TARGETS")
        out("Current battle stars:", analysis["minimum_battle"])
        out("Maximum battle stars:", analysis["maximum_battle"])
        out("Guaranteed war victory target:", analysis["guaranteed_win"])

        for key, label in LABELS.items():

            objective = new["objectives"][key]

            out()
            out(label.upper())
            out("Advanced status:", objective["status"])

            if objective["status"] != "CONTENDING":
                continue

            places = objective["qualifying_places"]

            out("Required finishing position: Top", places)

            out(
                "Minimum battle stars not excluded:",
                objective["minimum_battle_not_excluded"]
            )

            out(
                "Unconditional guaranteed target:",
                objective["guaranteed_battle_target"]
            )

            out(
                "Guaranteed target assuming victory:",
                objective["guaranteed_battle_assuming_win"]
            )

            for scenario in analysis["scenarios"]:

                if not scenario["conditions"]:
                    continue

                out()
                out("Conditional rival outcomes:")

                for a, b, result in scenario["conditions"]:

                    if result == "DRAW":
                        out(
                            new["names"][a], "/",
                            new["names"][b], "draw"
                        )
                    else:
                        winner = a if result == "A" else b
                        out(new["names"][winner], "wins")

                possible, guaranteed = fr.thresholds(
                    scenario["records"], places
                )

                out("Minimum not excluded:", possible)
                out("Guaranteed battle-star target:", guaranteed)

                if possible is None:
                    out("Qualification excluded within this scenario.")
                elif guaranteed is None:
                    out("Qualification not excluded, but not guaranteed.")

        if new["destruction_bounds_available"]:

            out()
            out("CUMULATIVE DESTRUCTION BOUNDS")

            for tag, bounds in sorted(
                new["destruction_bounds"].items(),
                key=lambda item: -item[1]["ceiling"]
            ):

                out(
                    new["names"][tag],
                    "| Floor:", round(bounds["floor"], 4),
                    "| Ceiling:", round(bounds["ceiling"], 4)
                )

        out()
        out("None means no verified target within current bounds.")

    out()
    out("===== END OF UNIFIED QUALIFICATION INTELLIGENCE =====")

    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--season")
    args = parser.parse_args()
    print(render(args.season))
