import argparse
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import story_radar as radar

EASTERN = ZoneInfo("America/New_York")
NOW = datetime.now(timezone.utc)


def timestamp(value):
    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    ).astimezone(timezone.utc)


def local(value):
    return timestamp(value).astimezone(
        EASTERN
    ).strftime("%Y-%m-%d %I:%M:%S %p %Z")


def in_period(value, start):
    return start <= timestamp(value) <= NOW


def period_start(args):
    today = NOW.astimezone(EASTERN)
    midnight = today.replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    if args.daily:
        return midnight.astimezone(timezone.utc)

    if args.weekly:
        return (
            midnight - timedelta(days=midnight.weekday())
        ).astimezone(timezone.utc)

    if args.monthly:
        return midnight.replace(
            day=1
        ).astimezone(timezone.utc)

    value = datetime.strptime(
        args.since, "%Y-%m-%d %H:%M"
    )

    return value.replace(
        tzinfo=EASTERN
    ).astimezone(timezone.utc)


def classify_final(end_time, start):
    try:
        ended = datetime.strptime(
            end_time, "%Y%m%dT%H%M%S.%fZ"
        ).replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return "END TIME UNVERIFIED"

    if ended < start:
        return "HISTORICAL DISCOVERY"

    if ended > NOW:
        return "FINAL RESULT WITH UNEXPECTED END TIME"

    return "NEWLY COMPLETED WAR"


def active_at_cutoff(row, cutoff):
    try:
        started = datetime.strptime(
            row["start_time"], "%Y%m%dT%H%M%S.%fZ"
        ).replace(tzinfo=timezone.utc)

        ended = datetime.strptime(
            row["end_time"], "%Y%m%dT%H%M%S.%fZ"
        ).replace(tzinfo=timezone.utc)

        return started <= cutoff < ended

    except (ValueError, TypeError, KeyError, IndexError):
        return False


def war_updates(tag, name, path, start):
    print("\n" + "=" * 65)
    print(name, tag)

    if not path.exists():
        print("WARNING: Database unavailable.")
        return

    with radar.connect(path) as db:
        rows = db.execute("""
            SELECT *
            FROM family_wars
            ORDER BY season, round_number
        """).fetchall()

        finals = []
        new_attacks = []
        live = []
        streak_data = []

        for row in rows:
            war = json.loads(row["raw_json"])

            own = war["clan"]
            enemy = war["opponent"]

            if own["tag"] != tag:
                own, enemy = enemy, own

            if own["tag"] != tag:
                continue

            if row["state"] not in (
                "warEnded", "inWar"
            ):
                continue

            history = db.execute("""
                SELECT observed_at, raw_json
                FROM family_war_history
                WHERE war_tag=?
                ORDER BY observed_at
            """, (row["war_tag"],)).fetchall()

            first_seen = {}
            first_final = None

            for observation in history:
                raw = json.loads(observation["raw_json"])
                seen_at = observation["observed_at"]

                if (
                    raw.get("state") == "warEnded"
                    and first_final is None
                ):
                    first_final = seen_at

                for side in ("clan", "opponent"):
                    for member in raw[side].get("members", []):
                        for attack in member.get("attacks", []):
                            key = (
                                member["tag"],
                                attack["order"]
                            )

                            first_seen.setdefault(
                                key, seen_at
                            )

            offense = radar.extract(own, enemy, row)
            defense = radar.extract(enemy, own, row)

            if row["season"][:7] == radar.SEASON:
                streak_data.extend(offense)

            if (
                row["state"] == "warEnded"
                and (
                    active_at_cutoff(row, start)
                    or (
                        first_final
                        and in_period(first_final, start)
                    )
                )
            ):
                finals.append((
                    row, own, enemy, war, first_final
                ))

            if row["state"] == "inWar":
                live.append((row, own, enemy, war))

            for direction, attacks in (
                ("OFFENSE", offense),
                ("DEFENSE", defense)
            ):
                for attack in attacks:
                    key = (
                        attack["tag"],
                        attack["order"]
                    )

                    seen = first_seen.get(key)

                    if seen and in_period(seen, start):
                        new_attacks.append((
                            seen, direction, attack
                        ))

    print("\nFINAL WAR RESULTS AND CONTINUING COVERAGE")

    if not finals:
        print("No newly observed final results.")

    for row, own, enemy, war, observed in finals:
        print(
            "Round:", row["round_number"],
            "|", own["name"], own["stars"],
            "-", enemy["stars"], enemy["name"]
        )

        print(
            "Classification:",
            classify_final(row["end_time"], start)
        )
        print("War:", row["war_tag"])
        if active_at_cutoff(row, start):
            print("Continuity: ACTIVE AT PREVIOUS CUTOFF")
        if observed:
            print("Final result first observed:", local(observed))
        else:
            print("Final observation time unavailable.")
        print("Scheduled end:", row["end_time"])
        print(
            "Destruction:",
            own.get("destructionPercentage"),
            "-", enemy.get("destructionPercentage")
        )

        print(
            "Attacks used:",
            len(radar.extract(own, enemy, row)),
            "/", war.get("teamSize")
        )

    print("\nATTACKS FIRST OBSERVED DURING PERIOD")
    print(
        "These are observation times, not exact attack times."
    )
    print(
        "Historical backfill may include older attacks."
    )

    print("Attack records:", len(new_attacks))

    for seen, direction, attack in sorted(
        new_attacks,
        key=lambda x: timestamp(x[0])
    ):
        print(direction, "| First observed:", local(seen))
        print("Timing classification: Newly observed; actual attack time unverified")
        radar.attack_line(attack)

    print("\nEXCEPTIONAL PERFORMANCE CANDIDATES")

    for seen, direction, attack in new_attacks:
        gap = attack["gap"]
        stars = attack["stars"]
        destruction = attack["destruction"]

        reasons = []

        if direction == "OFFENSE":
            if stars == 3:
                reasons.append("Perfect attack")

                if gap is not None and gap > 0:
                    reasons.append(f"Giant Slayer TH +{gap}")

                duration = attack["duration"]

                if isinstance(duration, int) and 0 < duration <= 100:
                    reasons.append("Fast perfect attack")

            if stars == 2 and destruction >= 95:
                reasons.append("Near-perfect attack")

        elif gap is not None and gap <= 0:
            if stars <= 1:
                reasons.append("Exceptional defensive hold")

            elif stars == 2 and destruction <= 85:
                reasons.append("Notable defensive hold")

        if reasons:
            print(direction, "|", "; ".join(reasons))
            radar.attack_line(attack)

    print("\nCURRENT LIVE SCOREBOARDS")
    print("Continuing battles and newly started wars.")
    print("Included even without newly observed attacks.")
    print("Context only; not finalized results.")

    for row, own, enemy, war in live:
        print(
            "Round:", row["round_number"],
            "|", own["name"], own["stars"],
            "-", enemy["stars"], enemy["name"]
        )

        if active_at_cutoff(row, start):
            print("Continuity: CARRYOVER FROM PREVIOUS CUTOFF")
        else:
            print("Continuity: OTHER LIVE WAR CONTEXT")

        size = war.get("teamSize", 0)
        own_used = len(radar.extract(own, enemy, row))
        enemy_used = len(radar.extract(enemy, own, row))

        print("Our attacks:", own_used, "/", size)
        print("Enemy attacks:", enemy_used, "/", size)
        print("Our remaining:", max(0, size-own_used))
        print("Enemy remaining:", max(0, size-enemy_used))

        print(
            "Destruction:",
            own.get("destructionPercentage"),
            "-",
            enemy.get("destructionPercentage")
        )

        age = (NOW - timestamp(row["observed_at"])).total_seconds()

        if not 0 <= age <= 900:
            print("CAUTION: Live observation is stale.")

        try:
            deadline = datetime.strptime(
                row["end_time"], "%Y%m%dT%H%M%S.%fZ"
            ).replace(tzinfo=timezone.utc)

            if deadline <= NOW:
                print("CAUTION: Scheduled end passed; final result pending.")

        except (ValueError, TypeError):
            print("CAUTION: Scheduled end unverified.")

        print("Observed:", local(row["observed_at"]))
        print("Scheduled end:", row["end_time"])

    print("\nCONTINUING CWL STREAKS")
    print("Season context; may predate reporting period.")

    radar.streaks(streak_data)


def upgrades(start):
    print("\n===== POWER WATCH: PERIOD UPGRADES =====")

    for path, table, old in (
        (
            radar.MAIN,
            "player_upgrade_history",
            "previous_level"
        ),
        (
            radar.FAMILY,
            "upgrades",
            "old_level"
        ),
        (
            radar.SPECIAL,
            "special_upgrades",
            "previous_level"
        )
    ):
        print("\nSource:", path.name)

        if not path.exists():
            print("WARNING: Database unavailable.")
            continue

        with radar.connect(path) as db:
            rows = db.execute(f"""
                SELECT * FROM {table}
                ORDER BY detected_at
            """).fetchall()

        selected = [
            r for r in rows
            if in_period(r["detected_at"], start)
        ]

        print("Detected upgrades:", len(selected))

        for r in selected:
            clan = (
                r["clan_tag"]
                if "clan_tag" in r.keys()
                else (
                    "#FAMILYCLAN_5"
                    if path == radar.SPECIAL
                    else "#YOURCLANTAG"
                )
            )

            print(
                clan, "|",
                r["player_name"], r["player_tag"],
                "|", r["category"], r["item"],
                "|", r[old], "->", r["new_level"],
                "| Detected:", local(r["detected_at"]),
                "| Previous observation:",
                local(r["previous_observation"])
            )


def roster_changes(tag, name, path, table, start):
    print("\n---", name, "---")

    if not path.exists():
        print("WARNING: Database unavailable.")
        return

    query = f"""
        SELECT observed_at, raw_json
        FROM {table}
    """

    args = ()

    if table != "special_roster_history":
        query += " WHERE clan_tag=?"
        args = (tag,)

    query += " ORDER BY observed_at"

    with radar.connect(path) as db:
        rows = db.execute(query, args).fetchall()

    previous = None
    previous_time = None
    intervals = 0

    for row in rows:
        raw = json.loads(row["raw_json"])

        if isinstance(raw, dict):
            raw = raw.get(
                "items",
                raw.get(
                    "memberList",
                    raw.get("members", [])
                )
            )

        current = {m["tag"]: m for m in raw}
        observed = row["observed_at"]

        if (
            previous is not None
            and in_period(observed, start)
        ):
            intervals += 1

            print(
                "\nObservation interval:",
                local(previous_time),
                "to", local(observed)
            )

            if timestamp(previous_time) < start:
                print(
                    "CAUTION: Interval crosses report cutoff."
                    " Changes cannot be assigned entirely"
                    " to this reporting period."
                )

            for player_tag, member in current.items():
                if player_tag not in previous:
                    print(
                        "JOINED:",
                        member["name"], player_tag
                    )
                    continue

                for field in (
                    "donations",
                    "donationsReceived"
                ):
                    old = previous[player_tag].get(field)
                    new = member.get(field)

                    if not isinstance(old, int):
                        continue

                    if not isinstance(new, int):
                        continue

                    if new > old:
                        print(
                            member["name"], player_tag,
                            field, "+", new-old
                        )

                    elif new < old:
                        print(
                            member["name"], player_tag,
                            field, "COUNTER DECREASE"
                        )

            for player_tag in previous.keys() - current.keys():
                print(
                    "LEFT:",
                    previous[player_tag]["name"],
                    player_tag
                )

        previous = current
        previous_time = observed

    if intervals == 0:
        print("No new comparison intervals available.")

    if previous_time:
        print("Latest stored roster:", local(previous_time))


def main():
    parser = argparse.ArgumentParser(
        description="BNSN Broadcast Period Intelligence"
    )

    options = parser.add_mutually_exclusive_group(
        required=True
    )

    for option in ("daily", "weekly", "monthly"):
        options.add_argument(
            "--" + option, action="store_true"
        )

    options.add_argument("--since")
    options.add_argument("--season")

    args = parser.parse_args()

    print("===== BNSN BROADCAST PERIOD INTELLIGENCE =====")
    print("Generated:", NOW.astimezone(EASTERN).isoformat())

    if args.season:
        try:
            datetime.strptime(args.season, "%Y-%m")
        except ValueError:
            parser.error("Season must use YYYY-MM.")

        radar.SEASON = args.season

        print("Historical CWL month:", radar.SEASON)

        for tag, name, path in radar.CLANS:
            radar.clan_report(tag, name, path)

    else:
        start = period_start(args)

        if start > NOW:
            parser.error("Reporting cutoff is in the future.")

        print("Period start:", start.astimezone(EASTERN))
        print("Period end:", NOW.astimezone(EASTERN))
        print("Observation-based reporting.")
        print("No automatic editorial selections.")

        try:
            import subprocess, sys
            result = subprocess.run([sys.executable, "/opt/bnsn-player-war/regular_report.py", "--since", start.isoformat(), "--until", NOW.isoformat()], timeout=40, check=False)
            if result.returncode:
                print("WARNING: Detailed regular war intelligence unavailable.")
        except (OSError, subprocess.TimeoutExpired):
            print("WARNING: Detailed regular war intelligence unavailable.")

        for tag, name, path in radar.CLANS:
            war_updates(tag, name, path, start)

        upgrades(start)

        try:
            import hero_progression
            print(hero_progression.render(
                start, NOW, "Broadcast period"
            ))
        except Exception as exc:
            print(
                "WARNING: Hero progression unavailable.",
                type(exc).__name__
            )

        try:

            import progression_recognition

            print(progression_recognition.render(
                start=start,
                end=NOW,
                scope="Broadcast period"
            ))

        except Exception as exc:

            print(
                "WARNING: Combined progression recognition unavailable.",
                type(exc).__name__
            )

        print("\n===== CLAN PULSE: PERIOD CHANGES =====")

        for tag, name, path in radar.CLANS:
            if tag == "#YOURCLANTAG":
                roster_changes(
                    tag, name, radar.MAIN,
                    "clan_roster_history", start
                )

            elif path == radar.SPECIAL:
                roster_changes(
                    tag, name, radar.SPECIAL,
                    "special_roster_history", start
                )

            else:
                roster_changes(
                    tag, name, radar.FAMILY,
                    "roster_history", start
                )


    try:
        import league_clinching
        print(league_clinching.collect())
    except Exception as exc:
        print("WARNING: League clinching unavailable.",
              type(exc).__name__)

    try:
        import cwl_scenario_report
        print(cwl_scenario_report.render())
    except Exception as exc:
        print("WARNING: Round-end scenarios unavailable.",
              type(exc).__name__)

    try:
        import website_replay_intelligence as web_replays
        print(web_replays.render(start, NOW))
    except Exception as exc:
        print(
            "WARNING: Website replay report unavailable.",
            type(exc).__name__
        )

    print("\n===== AROUND THE LEAGUE: SEASON CONTEXT =====")
    print("Season-long scouting context.")
    print("May include performances before the reporting period.")
    print("Do not classify these automatically as new stories.")

    try:

        import around_the_league as atl

        league_reports = atl.collect(
            str(radar.SEASON)[:7]
        )

        if league_reports:
            print(atl.render(league_reports))
        else:
            print("No league records available for this season.")

    except Exception as exc:

        print(
            "WARNING: Around the League could not be generated.",
            type(exc).__name__,
            str(exc)
        )

    print("\\n===== ROAD TO GLORY: SEASON CONTEXT =====")
    print("Current CWL race intelligence, not period-only results.")
    print("Live standings and projections may change.")
    print("Do not automatically classify as new stories.")

    try:
        import cwl_race_intelligence as race

        race_reports = race.collect(
            str(radar.SEASON)[:7]
        )

        if race_reports:
            print(race.render(race_reports))
        else:
            print("No CWL race records available.")

    except Exception as exc:
        print(
            "WARNING: Road to Glory could not be generated.",
            type(exc).__name__,
            str(exc)
        )


    print("\n===== END OF BNSN NEWSROOM PACKAGE =====")


if __name__ == "__main__":
    main()
