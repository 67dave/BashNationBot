"""BNSN finalized round standings v0.19K-C2."""

import argparse
import json
import sqlite3

from pathlib import Path
from contextlib import closing
from decimal import Decimal
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
VERSION = "0.19K-C2"

TRACKED = {
    "#YOURCLANTAG": "#BashNation",
    "#FAMILYCLAN_2": "Mad RaM",
    "#FAMILYCLAN_3": "I Hawks",
    "#FAMILYCLAN_4": "The Shadow Gate",
    "#FAMILYCLAN_5": "Bash CWL"
}


def summarize(group, rows, through_round=None):
    raw = json.loads(group["raw_json"])

    clans = {
        c["tag"]: c["name"]
        for c in raw["clans"]
    }

    rounds = raw["rounds"]
    wars = {r["war_tag"]: r for r in rows}
    complete = 0
    accepted = []
    issues = []
    seen = set()

    for number, rnd in enumerate(rounds, 1):
        tags = rnd.get("warTags", [])
        participants = set()
        batch = []

        if (
            not tags
            or "#0" in tags
            or len(tags) != len(clans) // 2
            or len(set(tags)) != len(tags)
        ):
            issues.append(
                f"Round {number}: schedule incomplete"
            )
            break

        for tag in tags:
            row = wars.get(tag)

            if row is None or tag in seen:
                break

            war = json.loads(row["raw_json"])

            if war.get("state") != "warEnded":
                break

            a = war["clan"]["tag"]
            b = war["opponent"]["tag"]

            if (
                a == b
                or a not in clans
                or b not in clans
                or a in participants
                or b in participants
            ):
                break

            participants.update((a, b))
            batch.append((tag, row, war))

        if len(batch) != len(tags):
            issues.append(
                f"Round {number}: missing, invalid "
                "or unfinished wars"
            )
            break

        if participants != set(clans):
            issues.append(
                f"Round {number}: roster coverage incomplete"
            )
            break

        seen.update(tag for tag, _, _ in batch)
        accepted.extend(
            (number, row, war)
            for _, row, war in batch
        )
        complete = number

    target = (
        complete if through_round is None
        else through_round
    )

    if target < 0 or target > len(rounds):
        raise ValueError("Invalid requested round")

    result = {
        "version": VERSION,
        "group_id": group["group_id"],
        "season": str(group["season"])[:7],
        "tracked": [
            TRACKED[t] for t in clans if t in TRACKED
        ],
        "scoring_basis": "finalized_completed_rounds",
        "through_round": target,
        "latest_complete_round": complete,
        "total_rounds": len(rounds),
        "valid": target <= complete,
        "next_round_notes": issues,
        "rounds_excluded": list(
            range(target + 1, len(rounds) + 1)
        ),
        "standings": []
    }

    if target > complete:
        return result

    standings = {
        tag: {
            "tag": tag,
            "name": name,
            "battle_stars": 0,
            "bonus_stars": 0,
            "destruction_sum": Decimal("0"),
            "wins": 0,
            "losses": 0,
            "draws": 0,
            "completed_wars": 0
        }
        for tag, name in clans.items()
    }

    observations = []
    counted = 0

    for number, row, war in accepted:
        if number > target:
            continue

        counted += 1
        observations.append(row["observed_at"])

        a, b = war["clan"], war["opponent"]

        for own, enemy in ((a, b), (b, a)):
            t = standings[own["tag"]]

            score = (
                own["stars"],
                Decimal(str(own["destructionPercentage"]))
            )

            other = (
                enemy["stars"],
                Decimal(str(enemy["destructionPercentage"]))
            )

            t["battle_stars"] += score[0]
            t["destruction_sum"] += score[1]
            t["completed_wars"] += 1

            if score > other:
                t["wins"] += 1
                t["bonus_stars"] += 10
            elif score < other:
                t["losses"] += 1
            else:
                t["draws"] += 1

    ranked = list(standings.values())

    for t in ranked:
        t["league_points"] = (
            t["battle_stars"] + t["bonus_stars"]
        )

    ranked.sort(key=lambda t: (
        -t["league_points"],
        -t["destruction_sum"],
        t["tag"]
    ))

    previous = None
    rank = 0

    for index, t in enumerate(ranked, 1):
        score = (
            t["league_points"],
            t["destruction_sum"]
        )

        if score != previous:
            rank = index

        previous = score
        t["rank"] = rank
        t["destruction_sum"] = str(
            t["destruction_sum"]
        )

    result.update({
        "finalized_wars": counted,
        "expected_wars": target * len(clans) // 2,
        "oldest_source_observation": (
            min(observations) if observations else None
        ),
        "latest_source_observation": (
            max(observations) if observations else None
        ),
        "standings": ranked
    })

    return result


def collect(season, through_round=None, clan_tag=None):
    results = []

    for path in (
        ROOT / "data/clan.db",
        ROOT / "data/special/bash_cwl.db"
    ):
        if not path.is_file():
            continue

        with closing(sqlite3.connect(
            path.as_uri() + "?mode=ro",
            uri=True,
            timeout=15
        )) as db:

            db.row_factory = sqlite3.Row

            groups = db.execute("""
                SELECT * FROM family_groups
                WHERE substr(season,1,7)=?
                ORDER BY observed_at DESC
            """, (season,)).fetchall()

            seen = set()

            for group in groups:
                gid = group["group_id"]

                if gid in seen:
                    continue

                seen.add(gid)

                tags = {
                    c["tag"] for c in json.loads(
                        group["raw_json"]
                    )["clans"]
                }

                if not tags.intersection(TRACKED):
                    continue

                if clan_tag and clan_tag not in tags:
                    continue

                rows = db.execute("""
                    SELECT * FROM family_wars
                    WHERE group_id=?
                    AND substr(season,1,7)=?
                    ORDER BY observed_at
                """, (gid, season)).fetchall()

                result = summarize(
                    group, rows, through_round
                )

                result["source_database"] = str(
                    path.relative_to(ROOT)
                )

                results.append(result)

    return results


def render(results):
    lines = [
        "===== BNSN | FINALIZED ROUND STANDINGS =====",
        "Historical standings from completed rounds only.",
        "Live and later-round battle stars are excluded.",
        "Only finalized victory bonuses are included.",
        "Generated UTC: " +
        datetime.now(timezone.utc).isoformat()
    ]

    for r in results:
        lines.extend([
            "",
            "=" * 65,
            "TRACKED CLANS: " + ", ".join(r["tracked"]),
            "Season: " + r["season"],
            f"Requested round: {r['through_round']}",
            f"Latest fully completed round: "
            f"{r['latest_complete_round']}",
        ])

        if not r["valid"]:
            lines.append(
                "STANDINGS WITHHELD: Round incomplete."
            )
            continue

        lines.extend([
            f"Finalized wars: {r['finalized_wars']}"
            f"/{r['expected_wars']}",
            f"Excluded rounds: {r['rounds_excluded']}",
            "Latest source observation: " +
            str(r["latest_source_observation"]),
            "SCORING BASIS: FINALIZED COMPLETED ROUNDS",
            "Rank | Clan | Battle | Bonus | Total | W-L-D"
        ])

        for t in r["standings"]:
            lines.append(
                f"{t['rank']} | {t['name']} | "
                f"{t['battle_stars']} | "
                f"{t['bonus_stars']} | "
                f"{t['league_points']} | "
                f"{t['wins']}-{t['losses']}-{t['draws']}"
            )

    lines.append(
        "\n===== FINALIZED ROUND STANDINGS COMPLETE ====="
    )

    return "\n".join(lines)


if __name__ == "__main__":
    from zoneinfo import ZoneInfo

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--season",
        default=datetime.now(
            ZoneInfo("America/New_York")
        ).strftime("%Y-%m")
    )

    parser.add_argument("--round", type=int)
    parser.add_argument("--clan")
    parser.add_argument("--json", action="store_true")

    args = parser.parse_args()

    results = collect(
        args.season, args.round, args.clan
    )

    print(
        json.dumps(results, indent=2, ensure_ascii=False)
        if args.json else render(results)
    )
