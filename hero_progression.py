"""BashNation Core shared hero progression intelligence."""

import argparse
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

VERSION = "0.19M-A2"
BASE = Path(__file__).resolve().parent
EASTERN = ZoneInfo("America/New_York")
UTC = timezone.utc

CLANS = {
    "#YOURCLANTAG": "#BashNation",
    "#FAMILYCLAN_2": "Mad RaM",
    "#FAMILYCLAN_3": "I Hawks",
    "#FAMILYCLAN_4": "The Shadow Gate",
    "#FAMILYCLAN_5": "Bash CWL",
}

SOURCES = [
    (
        "Home clan",
        "data/clan.db",
        "player_upgrade_history",
        "previous_level",
        "#YOURCLANTAG",
    ),
    (
        "Family clans",
        "data/family/players.db",
        "upgrades",
        "old_level",
        None,
    ),
    (
        "Bash CWL",
        "data/special/bash_cwl.db",
        "special_upgrades",
        "previous_level",
        "#FAMILYCLAN_5",
    ),
]


def timestamp(value):
    result = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    if result.tzinfo is None:
        raise ValueError("Missing timestamp timezone")

    return result.astimezone(UTC)


def month_start(now):
    return now.astimezone(EASTERN).replace(
        day=1,
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    ).astimezone(UTC)


def village_name(value):
    value = str(value).strip().lower()

    return {
        "home": "Home Village",
        "builderbase": "Builder Base",
    }.get(value, "Unknown village")


def collect(start, end=None, base=BASE):

    end = end or datetime.now(UTC)

    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError("Timezone-aware boundaries required")

    if start > end:
        raise ValueError("Invalid reporting interval")

    observations = []
    coverage = []
    warnings = []

    for label, filename, table, old, fixed_clan in SOURCES:

        path = Path(base) / filename

        try:
            with closing(sqlite3.connect(
                path.resolve().as_uri() + "?mode=ro",
                uri=True,
                timeout=15,
            )) as db:

                db.row_factory = sqlite3.Row

                clan_column = (
                    "clan_tag" if fixed_clan is None
                    else "NULL AS clan_tag"
                )

                rows = db.execute(f"""
                    SELECT player_tag, player_name,
                           {clan_column},
                           village, item,
                           {old} AS old_level,
                           new_level,
                           previous_observation,
                           detected_at
                    FROM {table}
                    WHERE LOWER(category)
                        IN ('hero', 'heroes')
                """).fetchall()

                earliest = None
                latest = None
                selected = 0

                for row in rows:

                    try:
                        detected = timestamp(row["detected_at"])
                        previous = timestamp(
                            row["previous_observation"]
                        )

                        before = int(row["old_level"])
                        after = int(row["new_level"])

                        tag = str(
                            row["player_tag"] or ""
                        ).strip().upper()

                        hero = str(
                            row["item"] or ""
                        ).strip()

                        if (
                            not tag.startswith("#")
                            or not hero
                            or before < 0
                            or after <= before
                            or previous > detected
                        ):
                            raise ValueError("Invalid observation")

                        earliest = (
                            detected if earliest is None
                            else min(earliest, detected)
                        )

                        latest = (
                            detected if latest is None
                            else max(latest, detected)
                        )

                        if detected > end:
                            continue

                        clan = fixed_clan or row["clan_tag"]

                        observations.append({
                            "tag": tag,
                            "name": row["player_name"] or tag,
                            "clan": clan or "Unknown",
                            "village": village_name(
                                row["village"]
                            ),
                            "hero": hero,
                            "before": before,
                            "after": after,
                            "previous": previous,
                            "detected": detected,
                        })

                        if detected >= start:
                            selected += 1

                    except (ValueError, TypeError, AttributeError):
                        warnings.append(
                            f"{label}: invalid hero observation"
                        )

                coverage.append({
                    "source": label,
                    "earliest": earliest,
                    "latest": latest,
                    "selected": selected,
                })

        except sqlite3.Error as exc:
            warnings.append(
                f"{label}: source unavailable "
                f"({type(exc).__name__})"
            )

    players = aggregate(observations, start)

    return {
        "version": VERSION,
        "start": start,
        "end": end,
        "coverage": coverage,
        "warnings": warnings,
        "observations": sum(
            source["selected"] for source in coverage
        ),
        "players": players,
    }


def aggregate(observations, start):

    players = {}
    seen = set()

    observations = sorted(
        observations,
        key=lambda r: (
            r["detected"],
            str(r["clan"]),
            r["tag"],
        ),
    )

    for row in observations:

        if row["detected"] < start:
            for level in range(
                row["before"] + 1,
                row["after"] + 1,
            ):
                seen.add((
                    row["tag"],
                    row["village"],
                    row["hero"].casefold(),
                    level,
                ))
            continue

        key = (row["tag"], row["village"])

        player = players.setdefault(key, {
            "tag": row["tag"],
            "name": row["name"],
            "village": row["village"],
            "clans": set(),
            "heroes": defaultdict(set),
            "clan_gains": defaultdict(int),
            "events": [],
            "boundary_gains": 0,
        })

        player["name"] = row["name"]
        player["clans"].add(row["clan"])

        hero_key = row["hero"].casefold()
        gained = []

        for level in range(
            row["before"] + 1,
            row["after"] + 1,
        ):

            identity = (
                row["tag"],
                row["village"],
                hero_key,
                level,
            )

            if identity in seen:
                continue

            seen.add(identity)

            display_name = next(
                (
                    name for name in player["heroes"]
                    if name.casefold() == hero_key
                ),
                row["hero"],
            )

            player["heroes"][display_name].add(level)
            player["clan_gains"][row["clan"]] += 1
            gained.append(level)

        if not gained:
            continue

        crosses = row["previous"] < start

        if crosses:
            player["boundary_gains"] += len(gained)

        player["events"].append({
            **row,
            "credited_levels": gained,
            "crosses_cutoff": crosses,
        })

    results = []

    for player in players.values():

        if not player["events"]:
            continue

        player["levels_gained"] = sum(
            len(levels)
            for levels in player["heroes"].values()
        )

        player["heroes_upgraded"] = len({
            hero.casefold()
            for hero in player["heroes"]
        })

        results.append(player)

    return sorted(results, key=lambda p: (
        -p["levels_gained"],
        -p["heroes_upgraded"],
        p["name"].casefold(),
        p["tag"],
    ))


def local(value):
    if value is None:
        return "No recorded observations"

    return value.astimezone(EASTERN).isoformat()


def render(start=None, end=None, scope="Monthly"):

    end = end or datetime.now(UTC)
    start = start or month_start(end)

    report = collect(start, end)
    players = report["players"]

    lines = [
        "===== POWER WATCH: HERO PROGRESSION =====",
        f"Engine version: {VERSION}",
        f"Scope: {scope}",
        f"Period start: {local(start)}",
        f"Period end: {local(end)}",
        "",
        "Observed hero level gains only.",
        "Hero equipment, pets and troops are excluded.",
        "Detection time is not exact completion time.",
        "Coverage varies across collectors.",
        "These are recognition candidates, not awarded honors.",
        "",
        "SOURCE COVERAGE",
    ]

    for source in report["coverage"]:

        lines.extend([
            source["source"],
            "  Earliest hero upgrade detection: "
            + local(source["earliest"]),
            "  Latest hero upgrade detection: "
            + local(source["latest"]),
            f"  Period records: {source['selected']}",
        ])

    for warning in report["warnings"]:
        lines.append("WARNING: " + warning)

    lines.extend([
        "",
        f"Hero upgrade records: {report['observations']}",
        "Distinct player accounts: "
        + str(len({p["tag"] for p in players})),
        "Total unique hero levels gained: "
        + str(sum(p["levels_gained"] for p in players)),
        "Includes gains detected across period boundaries.",
        "Such gains are separately flagged below.",
    ])

    for village in (
        "Home Village",
        "Builder Base",
        "Unknown village",
    ):

        ranked = [
            p for p in players if p["village"] == village
        ]

        lines.extend([
            "",
            f"--- {village.upper()} HERO PROGRESSION ---",
            f"Players with observed gains: {len(ranked)}",
            "Players with multiple levels gained: "
            + str(sum(
                p["levels_gained"] >= 2 for p in ranked
            )),
        ])

        for position, p in enumerate(ranked, 1):

            clans = ", ".join(
                CLANS.get(c, c)
                for c in sorted(p["clans"])
            )

            lines.append(
                f"{position}. {p['name']} {p['tag']} | "
                f"{clans} | "
                f"+{p['levels_gained']} hero levels | "
                f"{p['heroes_upgraded']} different heroes"
            )

            if p["levels_gained"] >= 2:
                lines.append(
                    "  MULTIPLE HERO LEVEL GAINS"
                )

            if p["heroes_upgraded"] >= 2:
                lines.append(
                    "  MULTIPLE HEROES UPGRADED"
                )

            if p["boundary_gains"]:
                lines.append(
                    "  Levels with uncertain period attribution: "
                    + str(p["boundary_gains"])
                )

            for hero, levels in sorted(
                p["heroes"].items()
            ):

                gained = ",".join(
                    map(str, sorted(levels))
                )

                lines.append(
                    f"  {hero}: +{len(levels)} levels | "
                    f"Reached levels: {gained}"
                )

            for event in p["events"]:

                caution = (
                    " | CROSSES PERIOD CUTOFF"
                    if event["crosses_cutoff"]
                    else ""
                )

                lines.append(
                    f"  Evidence: {event['hero']} "
                    f"{event['before']} -> {event['after']} | "
                    f"Clan: {event['clan']} | "
                    f"Previous: {local(event['previous'])} | "
                    f"Detected: {local(event['detected'])}"
                    + caution
                )

        if not ranked:
            lines.append("No qualifying gains observed.")

    lines.extend([
        "",
        "--- CLAN HERO PROGRESSION SUMMARY ---",
        "Unique gains credited to first detected clan.",
    ])

    for clan, name in CLANS.items():

        home = sum(
            p["clan_gains"].get(clan, 0)
            for p in players
            if p["village"] == "Home Village"
        )

        builder = sum(
            p["clan_gains"].get(clan, 0)
            for p in players
            if p["village"] == "Builder Base"
        )

        lines.append(
            f"{name} {clan} | "
            f"Home Village: +{home} | "
            f"Builder Base: +{builder}"
        )

    lines.append(
        "===== END OF HERO PROGRESSION ====="
    )

    return "\n".join(lines)


def main():

    parser = argparse.ArgumentParser()
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--month")
    options.add_argument("--since")
    args = parser.parse_args()

    now = datetime.now(UTC)

    if args.since:

        start = datetime.strptime(
            args.since, "%Y-%m-%d %H:%M"
        ).replace(tzinfo=EASTERN).astimezone(UTC)

        print(render(start, now, "Broadcast period"))

    elif args.month:

        start = datetime.strptime(
            args.month, "%Y-%m"
        ).replace(tzinfo=EASTERN)

        if start.month == 12:
            finish = start.replace(
                year=start.year + 1, month=1
            )
        else:
            finish = start.replace(
                month=start.month + 1
            )

        from datetime import timedelta

        end = min(
            finish.astimezone(UTC)
            - timedelta(microseconds=1),
            now,
        )

        print(render(
            start.astimezone(UTC),
            end,
            "Calendar month " + args.month,
        ))

    else:
        print(render(end=now))


if __name__ == "__main__":
    main()
