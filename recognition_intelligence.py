import json
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import story_radar as radar

EASTERN = ZoneInfo("America/New_York")
NOW = datetime.now(timezone.utc)
START = NOW.astimezone(EASTERN).replace(
    day=1, hour=0, minute=0, second=0, microsecond=0
).astimezone(timezone.utc)

MODELS = [
    (
        "#BashNation", "#YOURCLANTAG", radar.MAIN,
        "player_upgrade_history", "player_level_current",
        "previous_level", "player_profile_history",
        "clan_roster_history"
    ),
    (
        "Mad RaM", "#FAMILYCLAN_2", radar.FAMILY,
        "upgrades", "current_levels",
        "old_level", "player_history", "roster_history"
    ),
    (
        "I Hawks", "#FAMILYCLAN_3", radar.FAMILY,
        "upgrades", "current_levels",
        "old_level", "player_history", "roster_history"
    ),
    (
        "The Shadow Gate", "#FAMILYCLAN_4", radar.FAMILY,
        "upgrades", "current_levels",
        "old_level", "player_history", "roster_history"
    ),
    (
        "Bash CWL", "#FAMILYCLAN_5", radar.SPECIAL,
        "special_upgrades", "special_levels",
        "previous_level", "special_player_history",
        "special_roster_history"
    )
]


def timestamp(value):
    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    ).astimezone(timezone.utc)


def in_month(value):
    return START <= timestamp(value) <= NOW


def roster_rows(db, table, tag):
    if table == "special_roster_history":
        return db.execute(
            f"SELECT * FROM {table} ORDER BY observed_at"
        ).fetchall()

    return db.execute(
        f"SELECT * FROM {table} WHERE clan_tag=? "
        "ORDER BY observed_at", (tag,)
    ).fetchall()


def progression(db, model):
    name, tag, path, table, levels, old, profiles, roster = model

    print("\n===== POWER WATCH =====")

    if table == "upgrades":
        rows = db.execute(
            f"SELECT * FROM {table} WHERE clan_tag=? "
            "ORDER BY detected_at", (tag,)
        ).fetchall()
    else:
        rows = db.execute(
            f"SELECT * FROM {table} ORDER BY detected_at"
        ).fetchall()

    maximums = {
        (
            r["player_tag"], r["category"],
            r["village"], r["item"]
        ): r["max_level"]
        for r in db.execute(f"SELECT * FROM {levels}")
    }

    totals = defaultdict(lambda: [0, 0])
    names = {}
    events = 0
    increases = 0

    for r in rows:
        if not in_month(r["detected_at"]):
            continue

        delta = r["new_level"] - r[old]

        if delta <= 0:
            continue

        player = r["player_tag"]
        names[player] = r["player_name"]

        totals[player][0] += 1
        totals[player][1] += delta

        events += 1
        increases += delta

        key = (
            player, r["category"],
            r["village"], r["item"]
        )

        maximum = maximums.get(key)

        print(
            r["player_name"], player, "|",
            r["category"], "|", r["village"], "|",
            r["item"], "|",
            r[old], "->", r["new_level"],
            "| Detected:", r["detected_at"]
        )

        if maximum and r["new_level"] == maximum:
            print("MAXED OUT CANDIDATE")
            print("Matches currently reported maximum.")

        if timestamp(r["previous_observation"]) < START:
            print("Upgrade interval crosses month boundary.")

    print("\nUpgrade events:", events)
    print("Total level increases:", increases)

    print("\nPOWER PLAYER CANDIDATES")

    for player, values in sorted(
        totals.items(),
        key=lambda x: (-x[1][1], -x[1][0])
    ):
        print(
            names[player], player,
            "| Upgrade events:", values[0],
            "| Level increases:", values[1]
        )

    if not events:
        print("No upgrades detected during period.")

    print("\nTOWN HALL ADVANCEMENT")

    if profiles == "player_history":
        history = db.execute(
            f"SELECT * FROM {profiles} WHERE clan_tag=? "
            "ORDER BY observed_at", (tag,)
        )
    else:
        history = db.execute(
            f"SELECT * FROM {profiles} ORDER BY observed_at"
        )

    previous = {}
    found = False

    for r in history:
        profile = json.loads(r["raw_json"])

        player = r["player_tag"]
        level = profile.get("townHallLevel")

        if not isinstance(level, int):
            continue

        before = previous.get(player)

        if before and level > before[0] and in_month(
            r["observed_at"]
        ):
            found = True

            print(
                profile.get("name", player),
                player, "| TH", before[0], "->", level,
                "| Previous observation:", before[1],
                "| Detected:", r["observed_at"]
            )

        previous[player] = (level, r["observed_at"])

    if not found:
        print("No Town Hall increases detected.")


def contributors(db, model):
    name, tag, path, table, levels, old, profiles, roster = model

    print("\n===== CLAN CONTRIBUTOR =====")

    rows = roster_rows(db, roster, tag)

    totals = defaultdict(lambda: [0, 0])
    names = {}
    previous = {}
    previous_time = None
    resets = 0
    boundary = 0
    latest = {}
    latest_time = None

    for row in rows:
        observed = row["observed_at"]

        if timestamp(observed) > NOW:
            continue

        raw = json.loads(row["raw_json"])

        if isinstance(raw, dict):
            raw = raw.get("memberList", raw.get("items", []))

        current = {
            member["tag"]: member
            for member in raw
        }

        for player, member in current.items():
            names[player] = member.get("name", player)

            if not in_month(observed):
                continue

            before = previous.get(player)

            if before is None:
                continue

            if timestamp(previous_time) < START:
                boundary += 1
                continue

            for i, field in enumerate(
                ("donations", "donationsReceived")
            ):
                first = before.get(field)
                last = member.get(field)

                if not (
                    isinstance(first, int)
                    and isinstance(last, int)
                ):
                    continue

                if last < first:
                    resets += 1
                    continue

                totals[player][i] += last - first

        previous = current
        previous_time = observed

        latest = current
        latest_time = observed

    print("Roster snapshots:", len(rows))
    print("Latest observation:", latest_time)
    print("Counter decrease intervals excluded:", resets)
    print("Month boundary intervals excluded:", boundary)

    print("\nRECORDED DONATION INCREASES")

    print(
        "Total observed donations:",
        sum(v[0] for v in totals.values())
    )

    for player, values in sorted(
        totals.items(), key=lambda x: -x[1][0]
    ):
        if not any(values):
            continue

        print(
            names[player], player,
            "| Donated:", values[0],
            "| Received:", values[1]
        )

        for milestone in (100, 500, 1000, 2500, 5000):
            if values[0] >= milestone:
                print(
                    "CONTRIBUTION MILESTONE CANDIDATE:",
                    milestone
                )

    print("\nLATEST SEASONAL DONATION COUNTERS")

    for player, member in sorted(
        latest.items(),
        key=lambda x: x[1].get("donations", 0),
        reverse=True
    ):
        print(
            member.get("name", player), player,
            "| Donated:", member.get("donations", 0),
            "| Received:", member.get("donationsReceived", 0)
        )

    print("Current counters are not historical monthly totals.")
    print("First observations do not count as new donations.")


def activity():
    print("\n===== HOME CONSISTENCY WATCH =====")

    totals = defaultdict(set)
    attacks = defaultdict(int)
    names = {}

    with radar.connect(radar.MAIN) as db:
        rows = db.execute("""
            SELECT * FROM activity_evidence
            WHERE amount > 0
        """).fetchall()

    for r in rows:
        player = r["player_tag"]
        names[player] = r["player_name"]

        if (
            r["activity_date"]
            and r["activity_date"][:7]
            == START.astimezone(EASTERN).strftime("%Y-%m")
        ):
            totals[player].add(r["activity_date"])

        if (
            r["category"] == "war_attack"
            and in_month(r["interval_end"])
            and timestamp(r["interval_start"]) >= START
        ):
            attacks[player] += r["amount"]

    for player, days in sorted(
        totals.items(), key=lambda x: -len(x[1])
    ):
        print(
            names[player], player,
            "| Detected activity days:", len(days),
            "| Recorded war attacks:", attacks[player]
        )

    print("Activity evidence is not login history.")
    print("Equivalent affiliate activity tracking is not yet enabled.")


def main():
    print("===== BNSN PLAYER RECOGNITION INTELLIGENCE =====")
    print("Period start UTC:", START.isoformat())
    print("Generated UTC:", NOW.isoformat())
    print("Recognition candidates, not awarded honors.")
    print("Progression dates represent detection dates.")
    print("Donation increases represent observed counter changes.")

    for model in MODELS:
        name, tag, path = model[:3]

        print("\n" + "=" * 65)
        print(name, tag)

        if path == radar.SPECIAL:
            print("INDEPENDENT SPECIAL INTEREST")

        with radar.connect(path) as db:
            progression(db, model)
            contributors(db, model)

    activity()

    print("\n===== END OF BNSN PLAYER RECOGNITION =====")


if __name__ == "__main__":
    main()
