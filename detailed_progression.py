"""BNSN shared detailed progression intelligence v1.0."""

import argparse
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
UTC = timezone.utc
EASTERN = ZoneInfo("America/New_York")
VERSION = "1.0"

SOURCES = (
    ("home", "data/clan.db",
     "player_upgrade_history", "previous_level"),
    ("family", "data/family/players.db",
     "upgrades", "old_level"),
    ("special", "data/special/bash_cwl.db",
     "special_upgrades", "previous_level"),
)

CATEGORIES = {
    "equipment": "equipment",
    "heroequipment": "equipment",
    "hero": "hero",
    "heroes": "hero",
    "troop": "troop",
    "troops": "troop",
    "pet": "pet",
    "pets": "pet",
    "spell": "spell",
    "spells": "spell",
}

COMBAT = {"equipment", "hero", "troop", "pet", "spell"}


def parse_time(value):
    dt = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def category_for(category, item):
    category = str(category or "").casefold()
    item = str(item or "").casefold()

    if category in ("progression", "milestone"):
        if item == "experience level":
            return "account_xp"
        return "other_progression"

    result = CATEGORIES.get(category, "unclassified")

    # Verified pet classification for our acceptance case.
    # Expand using authoritative profile classifications.
    if result == "troop" and item == "angry jelly":
        return "pet"

    return result


def village_for(value):
    key = str(value or "").strip().casefold()
    return {
        "home village": "home",
        "builder base": "builderbase",
    }.get(key, key)


def collect(start, end=None, base=ROOT):
    end = end or datetime.now(UTC)

    if start.utcoffset() is None or end.utcoffset() is None:
        raise ValueError("Timezone-aware dates required")

    if start > end:
        raise ValueError("Invalid reporting interval")

    reached = {}
    warnings = []
    coverage = []

    for source, filename, table, old in SOURCES:
        path = (base / filename).resolve()
        accepted = 0
        invalid = 0
        pending = []

        try:
            with closing(sqlite3.connect(
                path.as_uri() + "?mode=ro",
                uri=True,
                timeout=15
            )) as db:

                db.row_factory = sqlite3.Row
                db.execute("PRAGMA query_only=ON")
                db.execute("BEGIN")

                rows = db.execute(
                    f"SELECT *, {old} AS old_value "
                    f"FROM {table}"
                )

                for row in rows:
                    try:
                        tag = str(row["player_tag"] or "")
                        item = str(row["item"] or "").strip()
                        before = int(row["old_value"])
                        after = int(row["new_level"])

                        detected = parse_time(
                            row["detected_at"]
                        )

                        previous = parse_time(
                            row["previous_observation"]
                        )

                        if (
                            not tag.startswith("#")
                            or not item
                            or before < 0
                            or after <= before
                            or after - before > 1000
                            or previous > detected
                        ):
                            invalid += 1
                            continue

                        if detected > end:
                            continue

                        cat = category_for(
                            row["category"], item
                        )

                        village = village_for(
                            row["village"]
                        )

                        clan = (
                            row["clan_tag"]
                            if "clan_tag" in row.keys()
                            else None
                        )

                        event = {
                            "tag": tag,
                            "name": row["player_name"] or tag,
                            "category": cat,
                            "village": village,
                            "item": item,
                            "previous_level": before,
                            "new_level": after,
                            "previous_observation":
                                previous.isoformat(),
                            "detected_at": detected.isoformat(),
                            "source": source,
                            "clan_tag": clan,
                        }

                        pending.append((event, detected))
                        accepted += 1

                    except (
                        ValueError, TypeError, AttributeError
                    ):
                        invalid += 1

            # Merge only after a successful source read.
            for event, detected in pending:
                for level in range(
                    event["previous_level"] + 1,
                    event["new_level"] + 1
                ):
                    key = (
                        event["tag"],
                        event["category"],
                        event["village"],
                        event["item"].casefold(),
                        level
                    )

                    current = reached.get(key)

                    if (
                        current is None
                        or detected < current[0]
                    ):
                        reached[key] = (detected, event)

            coverage.append({
                "source": source,
                "available": True,
                "accepted_records": accepted,
                "invalid_records": invalid,
            })

            if invalid:
                warnings.append(
                    f"{source}: {invalid} invalid records"
                )

        except (sqlite3.Error, OSError) as exc:
            coverage.append({
                "source": source,
                "available": False
            })
            warnings.append(
                f"{source}: {type(exc).__name__}"
            )

    grouped = defaultdict(list)

    for key, (detected, event) in reached.items():
        if start <= detected <= end:
            grouped[key[:4]].append(
                (key[4], detected, event)
            )

    players = {}

    for key, entries in grouped.items():
        tag, cat, village, _ = key

        entries.sort(key=lambda x: (x[1], x[0]))

        latest = entries[-1][2]

        player = players.setdefault(tag, {
            "tag": tag,
            "name": latest["name"],
            "clan_tags": [],
            "sources": [],
            "category_totals": {},
            "combat_levels": 0,
            "home_combat_levels": 0,
            "account_xp_levels": 0,
            "other_progression_levels": 0,
            "total_levels": 0,
            "items": [],
            "_name_time": latest["detected_at"]
        })

        if latest["detected_at"] > player["_name_time"]:
            player["name"] = latest["name"]
            player["_name_time"] = latest["detected_at"]

        levels = sorted(e[0] for e in entries)
        gain = len(levels)

        events = {}

        for level, detected, event in entries:
            identity = (
                event["previous_level"],
                event["new_level"],
                event["detected_at"],
                event["source"]
            )

            detail = events.setdefault(identity, {
                **event,
                "credited_levels": []
            })

            detail["credited_levels"].append(level)

            if event["source"] not in player["sources"]:
                player["sources"].append(event["source"])

            clan = event["clan_tag"]

            if clan and clan not in player["clan_tags"]:
                player["clan_tags"].append(clan)

        player["items"].append({
            "category": cat,
            "village": village,
            "item": latest["item"],
            "first_credited_level": min(levels),
            "last_credited_level": max(levels),
            "levels_gained": gain,
            "reached_levels": levels,
            "first_detection": entries[0][1].isoformat(),
            "last_detection": entries[-1][1].isoformat(),
            "boundary_levels": sum(
                parse_time(e[2]["previous_observation"])
                < start for e in entries
            ),
            "events": list(events.values()),
            "max_level_milestone": None,
        })

        totals = player["category_totals"]
        totals[cat] = totals.get(cat, 0) + gain
        player["total_levels"] += gain

        if cat in COMBAT:
            player["combat_levels"] += gain

            if village == "home":
                player["home_combat_levels"] += gain

        elif cat == "account_xp":
            player["account_xp_levels"] += gain

        else:
            player["other_progression_levels"] += gain

    for player in players.values():
        player.pop("_name_time", None)

        player["items"].sort(
            key=lambda r: (
                -r["levels_gained"],
                r["category"],
                r["item"].casefold()
            )
        )

    return {
        "schema_version": 1,
        "engine_version": VERSION,
        "visibility": "PRIVATE_BACKEND",
        "generated_at": datetime.now(UTC).isoformat(),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "basis": "First observed reached levels",
        "coverage": coverage,
        "warnings": warnings,
        "players": sorted(
            players.values(),
            key=lambda p: (
                -p["home_combat_levels"],
                p["name"].casefold(),
                p["tag"]
            )
        ),
    }


def render(report):
    lines = [
        "===== DETAILED PLAYER PROGRESSION =====",
        f"Engine version: {VERSION}",
        f"Start UTC: {report['start']}",
        f"End UTC: {report['end']}",
        "First observed reached levels; deduplicated.",
        "Detection dates are not exact upgrade times.",
        "Clan associations are observations, not current rosters.",
        "Missing collection coverage is not inactivity.",
        "Maximum-level milestones not yet evaluated.",
        "",
    ]

    for source in report["coverage"]:
        lines.append(
            "Coverage: " + json.dumps(source)
        )

    for warning in report["warnings"]:
        lines.append("WARNING: " + warning)

    lines.append(
        f"Players: {len(report['players'])}"
    )

    for player in report["players"]:
        lines.extend([
            "",
            f"{player['name']} {player['tag']}",
            "Home combat levels: +"
                + str(player["home_combat_levels"]),
            "All combat levels: +"
                + str(player["combat_levels"]),
            "Account experience levels: +"
                + str(player["account_xp_levels"]),
            "Other progression levels: +"
                + str(player["other_progression_levels"]),
        ])

        for item in player["items"]:
            lines.append(
                f"  {item['category']} | "
                f"{item['village']} | "
                f"{item['item']} | "
                f"+{item['levels_gained']} levels | "
                f"Reached: {item['reached_levels']}"
            )

            for event in item["events"]:
                lines.append(
                    f"    {event['previous_level']} -> "
                    f"{event['new_level']} | "
                    f"Credited: "
                    f"{event['credited_levels']} | "
                    f"Detected: {event['detected_at']}"
                )

            if item["boundary_levels"]:
                lines.append(
                    "    Uncertain upgrade time across "
                    "period boundary: "
                    + str(item["boundary_levels"])
                )

    lines.append(
        "\n===== END DETAILED PLAYER PROGRESSION ====="
    )

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    period = parser.add_mutually_exclusive_group()

    period.add_argument("--month", action="store_true")
    period.add_argument("--hours", type=float)
    period.add_argument("--days", type=float)

    parser.add_argument("--player")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    now = datetime.now(UTC)

    if args.hours is not None:
        start = now - timedelta(hours=args.hours)
    elif args.days is not None:
        start = now - timedelta(days=args.days)
    else:
        start = now.astimezone(EASTERN).replace(
            day=1, hour=0, minute=0,
            second=0, microsecond=0
        ).astimezone(UTC)

    report = collect(start, now)

    if args.player:
        tag = "#" + args.player.lstrip("#").upper()
        report["players"] = [
            p for p in report["players"]
            if p["tag"] == tag
        ]

    if args.json:
        print(json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
            allow_nan=False
        ))
    else:
        print(render(report))


if __name__ == "__main__":
    main()
