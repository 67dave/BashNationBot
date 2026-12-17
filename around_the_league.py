"""BNSN league-wide opponent intelligence."""

import json
import sqlite3
import argparse

from pathlib import Path
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

from giveaway_eligibility import timestamp

DB = Path(__file__).resolve().parent / "data/clan.db"

FAMILY = {
    "#YOURCLANTAG": "BashNation",
    "#FAMILYCLAN_2": "Mad RaM",
    "#FAMILYCLAN_3": "Hawks",
    "#FAMILYCLAN_4": "The Shadow Gate"
}

EASTERN = ZoneInfo("America/New_York")


def connect():

    db = sqlite3.connect(
        DB.as_uri() + "?mode=ro",
        uri=True,
        timeout=15
    )

    db.row_factory = sqlite3.Row

    return db


def extract(war):

    size = war["teamSize"]

    if size <= 0:
        raise ValueError("Invalid team size")

    allowance = war.get("attacksPerMember", 1)

    if allowance != 1:
        raise ValueError("Unexpected CWL attack allowance")

    result = {}

    for side, other in (
        ("clan", "opponent"),
        ("opponent", "clan")
    ):

        team = war[side]
        enemy = war[other]

        members = team.get("members", [])

        if len(members) != size:
            raise ValueError("Incomplete roster")

        if len({p["tag"] for p in members}) != size:
            raise ValueError("Duplicate roster tags")

        defenders = {
            p["tag"]: p
            for p in enemy.get("members", [])
        }

        count = 0
        best = {}

        for player in members:

            attacks = player.get("attacks", [])

            if len(attacks) > allowance:
                raise ValueError("Invalid attack count")

            for attack in attacks:

                order = attack["order"]

                if order in result:
                    raise ValueError("Duplicate attack order")

                target = defenders[
                    attack["defenderTag"]
                ]

                stars = attack["stars"]
                destruction = attack[
                    "destructionPercentage"
                ]

                if not 0 <= stars <= 3:
                    raise ValueError("Invalid stars")

                if not 0 <= destruction <= 100:
                    raise ValueError("Invalid destruction")

                best[target["tag"]] = max(
                    best.get(target["tag"], (0, 0)),
                    (stars, destruction)
                )

                result[order] = {
                    "order": order,
                    "clan_tag": team["tag"],
                    "clan": team["name"],
                    "tag": player["tag"],
                    "name": player["name"],
                    "th": player["townhallLevel"],
                    "target_tag": target["tag"],
                    "target_name": target["name"],
                    "target_th": target["townhallLevel"],
                    "enemy_tag": enemy["tag"],
                    "enemy": enemy["name"],
                    "stars": stars,
                    "destruction": destruction,
                    "duration": attack.get("duration"),
                    "gap": (
                        target["townhallLevel"]
                        - player["townhallLevel"]
                    )
                }

                count += 1

        if count != team.get("attacks"):
            raise ValueError("Attack count mismatch")

        if sum(x[0] for x in best.values()) != team["stars"]:
            raise ValueError("Star total mismatch")

    return result


def timing(db, row, war, current):

    start = timestamp(war["startTime"])
    end = timestamp(war["endTime"])

    snapshots = db.execute("""
        SELECT observed_at, raw_json
        FROM family_war_history
        WHERE war_tag=?
    """, (row["war_tag"],)).fetchall()

    snapshots = sorted(
        snapshots,
        key=lambda s: timestamp(s["observed_at"])
    )

    bounds = {}
    previous_time = start
    previous_orders = set()

    for snapshot in snapshots:

        try:

            observed = timestamp(
                snapshot["observed_at"]
            )

            old = json.loads(snapshot["raw_json"])

            if old.get("state") not in (
                "preparation", "inWar", "warEnded"
            ):
                continue

            attacks = extract(old)
            orders = set(attacks)

            if not previous_orders.issubset(orders):
                continue

            if orders - set(current):
                continue

            if any(
                any(
                    attacks[k][field] != current[k][field]
                    for field in (
                        "tag", "target_tag",
                        "stars", "destruction"
                    )
                )
                for k in orders
            ):
                continue

            for order in orders - set(bounds):

                lower = max(start, previous_time)
                upper = min(observed, end)

                if lower > upper:
                    continue

                window = "unknown"

                if lower >= end - timedelta(hours=1):
                    window = "final_hour"

                elif lower >= end - timedelta(hours=6):
                    window = "late"

                elif upper <= start + timedelta(hours=6):
                    window = "early"

                elif (
                    lower >= start + timedelta(hours=6)
                    and upper <= end - timedelta(hours=6)
                ):
                    window = "middle"

                bounds[order] = {
                    "first_seen": observed.isoformat(),
                    "lower": lower.isoformat(),
                    "upper": upper.isoformat(),
                    "uncertainty_minutes": round(
                        (upper-lower).total_seconds()/60,
                        1
                    ),
                    "window": window
                }

            previous_time = observed
            previous_orders = orders

        except Exception:
            continue

    return bounds


def player_record():

    return {
        "name": "",
        "tag": "",
        "clan": "",
        "th": 0,
        "wars": 0,
        "attacks": 0,
        "stars": 0,
        "triples": 0,
        "destruction": 0,
        "missed": 0,
        "higher_triples": 0,
        "fastest_triple": None,
        "defenses": [],
        "attack_history": [],
        "timing": {
            "early": 0,
            "middle": 0,
            "late": 0,
            "final_hour": 0,
            "unknown": 0
        }
    }


def collect(season=None):

    season = season or datetime.now(
        EASTERN
    ).strftime("%Y-%m")

    reports = []

    with closing(connect()) as db:

        groups = db.execute("""
            SELECT *
            FROM family_groups
            WHERE substr(season,1,7)=?
        """, (season,)).fetchall()

        for group in groups:

            gid = group["group_id"]
            data = json.loads(group["raw_json"])

            clans = {
                c["tag"]: c["name"]
                for c in data["clans"]
            }

            tracked = [
                tag for tag in clans
                if tag in FAMILY
            ]

            if not tracked:
                continue

            report = {
                "group_id": gid,
                "season": season,
                "family": tracked,
                "clans": clans,
                "rounds": len(data["rounds"]),
                "players": defaultdict(player_record),
                "standings": defaultdict(lambda: {
                    "wars": 0,
                    "wins": 0,
                    "losses": 0,
                    "draws": 0,
                    "stars": 0,
                    "league_stars": 0,
                    "destruction": 0,
                    "attacks": 0,
                    "triples": 0,
                    "missed": 0
                }),
                "timing_players": defaultdict(
                    player_record
                ),
                "upcoming": {},
                "live": [],
                "issues": [],
                "finalized": 0,
                "timing_attacks": 0
            }

            rows = db.execute("""
                SELECT *
                FROM family_wars
                WHERE group_id=?
                  AND substr(season,1,7)=?
                ORDER BY round_number, war_tag
            """, (gid, season)).fetchall()

            expected = {
                tag
                for rnd in data["rounds"]
                for tag in rnd.get("warTags", [])
                if tag != "#0"
            }

            archived = {
                row["war_tag"] for row in rows
            }

            report["missing"] = sorted(
                expected - archived
            )

            report["archived"] = len(archived)

            report["released"] = len(expected)

            for row in rows:

                try:

                    war = json.loads(row["raw_json"])

                    a = war["clan"]
                    b = war["opponent"]

                    if (
                        a["tag"] not in clans
                        or b["tag"] not in clans
                    ):
                        raise ValueError("Unexpected clan")

                    if row["state"] != war["state"]:
                        raise ValueError("State mismatch")

                    state = row["state"]

                    if state == "preparation":

                        for own, enemy in ((a,b),(b,a)):

                            if own["tag"] in tracked:

                                report["upcoming"].setdefault(
                                    own["tag"],
                                    {
                                        "round": row["round_number"],
                                        "enemy": enemy,
                                        "start": war["startTime"]
                                    }
                                )

                        continue

                    if state not in ("inWar", "warEnded"):
                        continue

                    attacks = extract(war)

                    bounds = timing(
                        db, row, war, attacks
                    )

                    for order, attack in attacks.items():

                        key = (
                            attack["clan_tag"],
                            attack["tag"]
                        )

                        p = report["timing_players"][key]

                        p.update({
                            "name": attack["name"],
                            "tag": attack["tag"],
                            "clan": attack["clan"],
                            "th": attack["th"]
                        })

                        p["attacks"] += 1

                        evidence = bounds.get(order, {
                            "window": "unknown"
                        })

                        p["timing"][
                            evidence["window"]
                        ] += 1

                        report["timing_attacks"] += 1

                        attack["timing"] = evidence

                        attack["war_tag"] = row["war_tag"]
                        attack["round"] = row["round_number"]
                        attack["state"] = state

                    if state == "inWar":

                        report["live"].append({
                            "round": row["round_number"],
                            "clan": a["name"],
                            "opponent": b["name"],
                            "stars": a["stars"],
                            "opponent_stars": b["stars"],
                            "observed": row["observed_at"],
                            "end": war["endTime"]
                        })

                        continue

                    report["finalized"] += 1

                    for own, enemy in ((a,b),(b,a)):

                        tag = own["tag"]
                        t = report["standings"][tag]

                        own_score = (
                            own["stars"],
                            own["destructionPercentage"]
                        )

                        enemy_score = (
                            enemy["stars"],
                            enemy["destructionPercentage"]
                        )

                        won = own_score > enemy_score

                        t["wars"] += 1
                        t["wins"] += int(won)
                        t["losses"] += int(
                            own_score < enemy_score
                        )
                        t["draws"] += int(
                            own_score == enemy_score
                        )

                        t["stars"] += own["stars"]

                        t["league_stars"] += (
                            own["stars"] + 10*int(won)
                        )

                        t["destruction"] += own[
                            "destructionPercentage"
                        ]

                        for member in own["members"]:

                            key = (tag, member["tag"])

                            p = report["players"][key]

                            p.update({
                                "name": member["name"],
                                "tag": member["tag"],
                                "clan": own["name"],
                                "th": member["townhallLevel"]
                            })

                            p["wars"] += 1

                            outgoing = [
                                x for x in attacks.values()
                                if x["clan_tag"] == tag
                                and x["tag"] == member["tag"]
                            ]

                            incoming = [
                                x for x in attacks.values()
                                if x["enemy_tag"] == tag
                                and x["target_tag"] == member["tag"]
                            ]

                            missed = 1-len(outgoing)

                            p["missed"] += missed
                            t["missed"] += missed

                            for attack in outgoing:

                                p["attacks"] += 1
                                t["attacks"] += 1

                                p["stars"] += attack["stars"]

                                p["destruction"] += attack[
                                    "destruction"
                                ]

                                p["attack_history"].append(
                                    attack
                                )

                                if attack["stars"] == 3:

                                    p["triples"] += 1
                                    t["triples"] += 1

                                    if attack["gap"] > 0:
                                        p["higher_triples"] += 1

                                    duration = attack["duration"]

                                    if (
                                        isinstance(duration, int)
                                        and duration > 0
                                    ):

                                        old = p["fastest_triple"]

                                        p["fastest_triple"] = (
                                            duration
                                            if old is None
                                            else min(old, duration)
                                        )

                            if incoming:

                                p["defenses"].append(
                                    max(
                                        incoming,
                                        key=lambda x: (
                                            x["stars"],
                                            x["destruction"]
                                        )
                                    )
                                )

                except Exception as exc:

                    report["issues"].append(
                        f"{row['war_tag']}: {exc}"
                    )

            reports.append(report)


    priority = {
        "#YOURCLANTAG": 0,
        "#FAMILYCLAN_2": 1,
        "#FAMILYCLAN_3": 2,
        "#FAMILYCLAN_4": 3
    }

    reports.sort(
        key=lambda r: min(
            priority.get(tag, 99)
            for tag in r["family"]
        )
    )

    return reports


def late_count(p):

    return (
        p["timing"]["late"]
        + p["timing"]["final_hour"]
    )


def offensive_rank(p):

    count = max(1, p["attacks"])

    return (
        -p["triples"],
        -p["stars"]/count,
        -p["destruction"]/count,
        p["tag"]
    )


def render(reports):

    lines = []

    def out(*items):
        lines.append(" ".join(map(str, items)))

    out("===== BNSN | AROUND THE LEAGUE =====")

    out("Generated UTC:", datetime.now(
        timezone.utc
    ).isoformat())

    out("Performance: finalized wars only.")
    out("Timing: finalized and provisional live wars.")
    out("Timing windows are inferred, not exact attack times.")

    for r in reports:

        out("\n" + "="*70)

        out("FAMILY:", ", ".join(
            FAMILY[tag] for tag in r["family"]
        ))

        out("Clans:", len(r["clans"]))
        out("Rounds:", r["rounds"])
        out("Released wars:", r["released"])
        out("Archived wars:", r["archived"])
        out("Missing released wars:", len(r["missing"]))
        out("Finalized wars:", r["finalized"])
        out("Data issues:", len(r["issues"]))

        for issue in r["issues"]:
            out("REVIEW:", issue)

        out("\nLEAGUE WATCH")

        out("Reconstructed standings; equal scores may tie.")
        out("SCORING BASIS: ALL FINALIZED WARS")
        out("Live stars and secured live bonuses excluded.")
        out("May include finalized wars from incomplete rounds.")
        out("For round-end ranks, use FINALIZED ROUND STANDINGS.")

        standings = sorted(
            r["standings"].items(),
            key=lambda item: (
                -item[1]["league_stars"],
                -item[1]["destruction"]
            )
        )

        for tag, t in standings:

            rate = (
                100*t["triples"]/t["attacks"]
                if t["attacks"] else 0
            )

            out(
                r["clans"][tag],
                "|", t["league_stars"], "league stars",
                "|", f"{t['wins']}-{t['losses']}-{t['draws']}",
                "|", f"{rate:.1f}% triples",
                "|", t["missed"], "missed attacks"
            )

        opponents = [
            p for key, p in r["players"].items()
            if key[0] not in FAMILY
        ]


        out("\nCUMULATIVE DEFENSIVE INTELLIGENCE")
        out("Finalized wars only.")
        out("One strongest incoming attack per base per war.")
        out("Unattacked bases are not credited with holds.")
        out("Season context; not necessarily new stories.")

        for clan_tag, clan_name in r["clans"].items():

            members = [
                p for key, p in r["players"].items()
                if key[0] == clan_tag
            ]

            if not members:
                continue

            history = [
                a for p in members
                for a in p["defenses"]
            ]

            holds = [
                a for a in history
                if a["stars"] < 3
            ]

            defended = len(history)
            rostered = sum(p["wars"] for p in members)
            unattacked = rostered - defended

            rate = (
                100 * len(holds) / defended
                if defended else 0
            )

            out("\nCLAN:", clan_name, clan_tag)

            out("Defensive holds:", len(holds))
            out("Defended bases:", defended)
            out("Triple concessions:", defended-len(holds))
            out("Unattacked bases:", unattacked)

            out(
                "Defensive hold rate:",
                f"{rate:.2f}%" if defended else "Unknown"
            )

            for stars in range(3):

                out(
                    f"{stars}-star holds:",
                    sum(a["stars"] == stars for a in holds)
                )

            out("DEFENSIVE RESULTS BY ROUND")

            rounds = sorted({
                a["round"] for a in history
            })

            for rnd in rounds:

                received = [
                    a for a in history
                    if a["round"] == rnd
                ]

                count = sum(
                    a["stars"] < 3 for a in received
                )

                out(
                    "Round", rnd,
                    "| Holds:", count,
                    "| Defended:", len(received),
                    "| Tripled:", len(received)-count
                )

            out("REPEAT DEFENSIVE HEROES")

            for p in members:

                successful = [
                    a for a in p["defenses"]
                    if a["stars"] < 3
                ]

                if len(successful) >= 2:

                    out(
                        p["name"],
                        "| Holds:", len(successful),
                        "| Defended:", len(p["defenses"])
                    )

            out("PLAYERS NEVER TRIPLED")

            for p in members:

                records = p["defenses"]

                if records and all(
                    a["stars"] < 3 for a in records
                ):

                    out(
                        p["name"],
                        "| Defended wars:", len(records)
                    )

            out("INDIVIDUAL DEFENSIVE HOLDS")

            for p in members:

                for a in p["defenses"]:

                    if a["stars"] >= 3:
                        continue

                    out(
                        p["name"],
                        "| Round", a["round"],
                        "| Held", a["stars"], "stars",
                        "|", str(a["destruction"]) + "%",
                        "| Attacker:", a["name"],
                        "| Attacker TH:", a["th"],
                        "| Defender TH:", a["target_th"],
                        "| War:", a["war_tag"],
                        "| Order:", a["order"]
                    )

        out("\nOPPONENT SPOTLIGHT")

        perfect = [
            p for p in opponents
            if p["attacks"] >= 2
            and p["triples"] == p["attacks"]
            and p["missed"] == 0
        ]

        perfect.sort(key=offensive_rank)

        out("Perfect records (2+ attacks):", len(perfect))

        for p in perfect[:15]:

            out(
                p["name"], "|", p["clan"],
                "|", f"TH{p['th']}",
                "|", f"{p['triples']}/{p['attacks']} triples"
            )

        out("\nOPPONENT GIANT SLAYERS")

        giants = [
            (p, a)
            for p in opponents
            for a in p["attack_history"]
            if a["stars"] == 3 and a["gap"] > 0
        ]

        giants.sort(key=lambda item: (
            -item[1]["gap"],
            item[1]["duration"] or 999
        ))

        for p, a in giants[:12]:

            out(
                p["name"], "|", p["clan"],
                "|", f"TH{a['th']} vs TH{a['target_th']}",
                "|", "3 stars",
                "|", a["duration"], "seconds",
                "|", "Round", a["round"],
                "|", "Defender:", a["target_name"]
            )

        out("\nAGAINST THE CLOCK")

        timing_players = r["timing_players"]

        out("Attacks analyzed:", r["timing_attacks"])

        for window in (
            "early", "middle", "late",
            "final_hour", "unknown"
        ):

            out(window + ":", sum(
                p["timing"][window]
                for p in timing_players.values()
            ))

        repeat_late = [
            p for key, p in timing_players.items()
            if key[0] not in FAMILY
            and late_count(p) >= 2
        ]

        repeat_late.sort(key=lambda p: (
            -late_count(p),
            -p["timing"]["final_hour"],
            p["tag"]
        ))

        out("\nREPEAT LATE ATTACKERS")

        for p in repeat_late[:12]:

            out(
                p["name"], "|", p["clan"],
                "|", f"{late_count(p)}/{p['attacks']} late",
                "|", p["timing"]["unknown"], "unknown"
            )

        for own, upcoming in r["upcoming"].items():

            enemy = upcoming["enemy"]
            enemy_tag = enemy["tag"]

            out("\nBEHIND ENEMY LINES")

            out(
                FAMILY[own], "vs", enemy["name"],
                "| Round", upcoming["round"]
            )

            out("Preparation roster; subject to change.")

            roster = enemy.get("members", [])

            t = r["standings"].get(enemy_tag)

            if t:

                out(
                    "Historical record:",
                    t["wins"], "wins in",
                    t["wars"], "finalized wars"
                )

                if t["attacks"]:

                    out(
                        "Triple rate:",
                        f"{100*t['triples']/t['attacks']:.1f}%"
                    )

                out("Missed attacks:", t["missed"])

            out("\nOFFENSIVE THREATS")

            threats = [
                r["players"][(enemy_tag, m["tag"])]
                for m in roster
                if (enemy_tag, m["tag"]) in r["players"]
            ]

            threats.sort(key=offensive_rank)

            for p in threats[:10]:

                out(
                    p["name"],
                    "|", f"{p['triples']}/{p['attacks']} triples",
                    "|", p["higher_triples"], "higher-TH triples",
                    "|", p["missed"], "missed attacks"
                )

            out("\nTHE UNBREAKABLES")

            holds = 0
            unknown = 0

            for m in roster:

                p = r["players"].get(
                    (enemy_tag, m["tag"])
                )

                history = p["defenses"] if p else []

                if not history:

                    unknown += 1
                    continue

                if any(
                    a["stars"] == 3 for a in history
                ):
                    continue

                holds += 1

                best = max(
                    history,
                    key=lambda a: (
                        a["stars"],
                        a["destruction"]
                    )
                )

                out(
                    m["name"],
                    "|", f"TH{m['townhallLevel']}",
                    "|", len(history), "defended wars",
                    "| Best attack:",
                    best["stars"], "stars,",
                    f"{best['destruction']}%"
                )

            out("Verified untripled bases:", holds)
            out("No defensive evidence:", unknown)

            out("\nNEXT OPPONENT TIMING")

            for m in roster:

                p = timing_players.get(
                    (enemy_tag, m["tag"])
                )

                if not p:
                    continue

                out(
                    p["name"],
                    "| Attacks:", p["attacks"],
                    "| Early:", p["timing"]["early"],
                    "| Late:", late_count(p),
                    "| Final hour:", p["timing"]["final_hour"],
                    "| Unknown:", p["timing"]["unknown"]
                )

        out("\nLIVE LEAGUE SCOREBOARD")

        for war in r["live"]:

            observed = timestamp(war["observed"])

            age = (
                datetime.now(timezone.utc) - observed
            ).total_seconds()

            status = (
                "RECENT OBSERVATION"
                if 0 <= age <= 900
                else "STALE OBSERVATION"
            )

            out(
                "Round", war["round"],
                "|", war["clan"], war["stars"],
                "-", war["opponent_stars"],
                war["opponent"],
                "|", status,
                "| Observed:", war["observed"]
            )

    try:

        import live_threat_intelligence as lt

        results, issues = lt.collect(reports)

        out("\n" + lt.render(results, issues))

    except Exception as exc:

        out(
            "WARNING: Live threat intelligence unavailable.",
            type(exc).__name__,
            str(exc)
        )


    out("\n===== AROUND THE LEAGUE REPORT COMPLETE =====")

    return "\n".join(lines)


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument("--season", default=None)

    args = parser.parse_args()

    print(render(collect(args.season)))
