import sqlite3
import json
import hashlib
import logging

from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "data" / "clan.db"
log = logging.getLogger("cwl_archive")


def now():
    return datetime.now(timezone.utc).isoformat()


def connect():
    return sqlite3.connect(DB_PATH, timeout=20)


def encode(data):
    return json.dumps(
        data, sort_keys=True, separators=(",", ":")
    )


def fingerprint(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def initialize():
    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS cwl_seasons (
                season_id TEXT PRIMARY KEY,
                season TEXT,
                clan_tag TEXT,
                state TEXT,
                first_seen TEXT,
                last_seen TEXT,
                raw_json TEXT
            );

            CREATE TABLE IF NOT EXISTS cwl_group_observations (
                season_id TEXT,
                fingerprint TEXT,
                observed_at TEXT,
                raw_json TEXT,
                PRIMARY KEY (season_id, fingerprint)
            );

            CREATE TABLE IF NOT EXISTS cwl_wars (
                war_tag TEXT PRIMARY KEY,
                season_id TEXT,
                round_number INTEGER,
                state TEXT,
                clan_tag TEXT,
                clan_name TEXT,
                opponent_tag TEXT,
                opponent_name TEXT,
                clan_stars INTEGER,
                opponent_stars INTEGER,
                clan_destruction REAL,
                opponent_destruction REAL,
                start_time TEXT,
                end_time TEXT,
                observed_at TEXT,
                raw_json TEXT
            );

            CREATE TABLE IF NOT EXISTS cwl_war_observations (
                war_tag TEXT,
                fingerprint TEXT,
                observed_at TEXT,
                raw_json TEXT,
                PRIMARY KEY (war_tag, fingerprint)
            );

            CREATE TABLE IF NOT EXISTS cwl_attacks (
                war_tag TEXT,
                attack_order INTEGER,
                attacker_tag TEXT,
                attacker_name TEXT,
                attacker_clan TEXT,
                defender_tag TEXT,
                defender_clan TEXT,
                stars INTEGER,
                destruction REAL,
                duration INTEGER,
                first_seen TEXT,
                last_seen TEXT,
                raw_json TEXT,
                PRIMARY KEY (war_tag, attack_order)
            );

            CREATE TABLE IF NOT EXISTS cwl_standings_history (
                season_id TEXT,
                fingerprint TEXT,
                observed_at TEXT,
                standings_json TEXT,
                PRIMARY KEY (season_id, fingerprint, observed_at)
            );

            CREATE INDEX IF NOT EXISTS idx_cwl_wars_season
            ON cwl_wars(season_id, round_number);

            CREATE INDEX IF NOT EXISTS idx_cwl_attacker
            ON cwl_attacks(attacker_tag);

            CREATE INDEX IF NOT EXISTS idx_cwl_defender
            ON cwl_attacks(defender_tag);

            CREATE INDEX IF NOT EXISTS idx_cwl_standings_time
            ON cwl_standings_history(season_id, observed_at);
        """)


def save_group(group, clan_tag):
    season = group.get("season")

    if not season:
        raise ValueError("CWL group has no season")

    season_id = f"{season}:{clan_tag}"
    observed = now()
    raw = encode(group)

    with connect() as db:
        db.execute("""
            INSERT INTO cwl_seasons
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(season_id) DO UPDATE SET
                state=excluded.state,
                last_seen=excluded.last_seen,
                raw_json=excluded.raw_json
        """, (
            season_id, season, clan_tag,
            group.get("state"), observed, observed, raw
        ))

        db.execute("""
            INSERT OR IGNORE INTO cwl_group_observations
            VALUES (?, ?, ?, ?)
        """, (
            season_id, fingerprint(raw), observed, raw
        ))

    return season_id


def save_war(season_id, round_number, war_tag, war):
    clan = war.get("clan", {})
    enemy = war.get("opponent", {})

    if not clan.get("tag") or not enemy.get("tag"):
        return

    observed = now()
    raw = encode(war)

    with connect() as db:
        previous = db.execute("""
            SELECT state FROM cwl_wars WHERE war_tag=?
        """, (war_tag,)).fetchone()

        if previous and previous[0] == "warEnded":
            if war.get("state") != "warEnded":
                return

        db.execute("""
            INSERT OR REPLACE INTO cwl_wars
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            war_tag, season_id, round_number,
            war.get("state"),
            clan["tag"], clan.get("name"),
            enemy["tag"], enemy.get("name"),
            clan.get("stars", 0),
            enemy.get("stars", 0),
            clan.get("destructionPercentage", 0),
            enemy.get("destructionPercentage", 0),
            war.get("startTime"),
            war.get("endTime"),
            observed, raw
        ))

        db.execute("""
            INSERT OR IGNORE INTO cwl_war_observations
            VALUES (?, ?, ?, ?)
        """, (
            war_tag, fingerprint(raw), observed, raw
        ))

        for attacker_side, defender_side in (
            (clan, enemy), (enemy, clan)
        ):
            for member in attacker_side.get("members", []):
                for attack in member.get("attacks", []):
                    if "order" not in attack:
                        continue

                    db.execute("""
                        INSERT INTO cwl_attacks
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(war_tag, attack_order)
                        DO UPDATE SET
                            stars=excluded.stars,
                            destruction=excluded.destruction,
                            duration=excluded.duration,
                            last_seen=excluded.last_seen,
                            raw_json=excluded.raw_json
                    """, (
                        war_tag,
                        attack["order"],
                        member["tag"],
                        member.get("name"),
                        attacker_side["tag"],
                        attack.get("defenderTag"),
                        defender_side["tag"],
                        attack.get("stars", 0),
                        attack.get("destructionPercentage", 0),
                        attack.get("duration"),
                        observed,
                        observed,
                        encode(attack)
                    ))


def calculate_standings(season_id, failures=0):
    with connect() as db:
        group_row = db.execute("""
            SELECT raw_json FROM cwl_seasons
            WHERE season_id=?
        """, (season_id,)).fetchone()

        if not group_row:
            return []

        group = json.loads(group_row[0])

        standings = {
            c["tag"]: {
                "tag": c["tag"],
                "name": c.get("name"),
                "stars": 0,
                "bonus_stars": 0,
                "total_stars": 0,
                "destruction": 0,
                "wins": 0,
                "losses": 0,
                "draws": 0,
                "completed": 0,
                "in_progress": 0,
                "attacks_used": 0,
                "attacks_remaining": 0
            }
            for c in group.get("clans", [])
        }

        wars = db.execute("""
            SELECT raw_json FROM cwl_wars
            WHERE season_id=?
        """, (season_id,)).fetchall()

        for (raw,) in wars:
            war = json.loads(raw)
            state = war.get("state")

            if state not in ("inWar", "warEnded"):
                continue

            clan = war["clan"]
            enemy = war["opponent"]

            if clan["tag"] not in standings:
                continue

            if enemy["tag"] not in standings:
                continue

            for side in (clan, enemy):
                row = standings[side["tag"]]

                used = sum(
                    len(m.get("attacks", []))
                    for m in side.get("members", [])
                )

                row["stars"] += side.get("stars", 0)
                row["destruction"] += side.get(
                    "destructionPercentage", 0
                )
                row["attacks_used"] += used

                if state == "inWar":
                    row["in_progress"] += 1
                    allowed = war.get("attacksPerMember", 1)
                    row["attacks_remaining"] += max(
                        0, war.get("teamSize", 0) * allowed - used
                    )

                if state == "warEnded":
                    row["completed"] += 1

            if state == "warEnded":
                a = (
                    clan.get("stars", 0),
                    clan.get("destructionPercentage", 0)
                )

                b = (
                    enemy.get("stars", 0),
                    enemy.get("destructionPercentage", 0)
                )

                ca = standings[clan["tag"]]
                cb = standings[enemy["tag"]]

                if a > b:
                    ca["wins"] += 1
                    ca["bonus_stars"] += 10
                    cb["losses"] += 1

                elif b > a:
                    cb["wins"] += 1
                    cb["bonus_stars"] += 10
                    ca["losses"] += 1

                else:
                    ca["draws"] += 1
                    cb["draws"] += 1

        result = list(standings.values())

        for row in result:
            row["total_stars"] = (
                row["stars"] + row["bonus_stars"]
            )

        result.sort(
            key=lambda r: (
                -r["total_stars"],
                -r["destruction"],
                r["tag"]
            )
        )

        previous_score = None
        rank = 0

        for i, row in enumerate(result, 1):
            score = (
                row["total_stars"],
                row["destruction"]
            )

            if score != previous_score:
                rank = i

            row["rank"] = rank
            previous_score = score

        payload = {
            "provisional": True,
            "failed_requests": failures,
            "clans": result
        }

        raw = encode(payload)
        digest = fingerprint(raw)

        previous = db.execute("""
            SELECT fingerprint
            FROM cwl_standings_history
            WHERE season_id=?
            ORDER BY observed_at DESC LIMIT 1
        """, (season_id,)).fetchone()

        if not previous or previous[0] != digest:
            db.execute("""
                INSERT INTO cwl_standings_history
                VALUES (?, ?, ?, ?)
            """, (season_id, digest, now(), raw))

    return result


initialize()
