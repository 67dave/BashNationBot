import db_archive
import cwl_archive
import player_progression
import asyncio
import json
import logging
import sqlite3

from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

DB_PATH = Path(__file__).resolve().parent / "data" / "clan.db"
log = logging.getLogger("tracking")


def now():
    return datetime.now(timezone.utc).isoformat()


def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(DB_PATH)


def initialize():
    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS wars (
                war_id TEXT PRIMARY KEY,
                war_type TEXT NOT NULL,
                opponent TEXT,
                start_time TEXT,
                end_time TEXT,
                state TEXT,
                updated_at TEXT,
                raw_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS participation (
                war_id TEXT,
                player_tag TEXT,
                player_name TEXT,
                attacks_allowed INTEGER,
                attacks_used INTEGER,
                stars INTEGER,
                PRIMARY KEY (war_id, player_tag)
            );

            CREATE TABLE IF NOT EXISTS player_snapshots (
                player_tag TEXT,
                player_name TEXT,
                observed_at TEXT,
                war_stars INTEGER,
                cwl_stars INTEGER,
                PRIMARY KEY (player_tag, observed_at)
            );

            CREATE TABLE IF NOT EXISTS tracking_checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                checked_at TEXT,
                category TEXT,
                success INTEGER,
                detail TEXT
            );
        """)


def record_check(category, success, detail):
    with connect() as db:
        db.execute(
            """INSERT INTO tracking_checks
               (checked_at, category, success, detail)
               VALUES (?, ?, ?, ?)""",
            (now(), category, int(success), detail)
        )


def save_war(war, clan_tag, war_type, war_tag=None):
    if not war.get("endTime"):
        return False

    sides = [war.get("clan", {}), war.get("opponent", {})]

    clan = next(
        (side for side in sides
         if side.get("tag") == clan_tag),
        None
    )

    if clan is None:
        return False

    opponent = sides[1] if clan is sides[0] else sides[0]

    war_id = war_tag or (
        f"{war_type}:{clan_tag}:{war['endTime']}"
    )

    allowed = war.get(
        "attacksPerMember",
        1 if war_type == "CWL" else 2
    )

    with connect() as db:
        previous = db.execute(
            "SELECT state FROM wars WHERE war_id = ?",
            (war_id,)
        ).fetchone()

        if previous and previous[0] == "warEnded":
            if war.get("state") != "warEnded":
                return False

        db.execute("""
            INSERT OR REPLACE INTO wars
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            war_id,
            war_type,
            opponent.get("name"),
            war.get("startTime"),
            war.get("endTime"),
            war.get("state"),
            now(),
            json.dumps(war)
        ))

        for member in clan.get("members", []):
            attacks = member.get("attacks", [])

            db.execute("""
                INSERT OR REPLACE INTO participation
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                war_id,
                member["tag"],
                member["name"],
                allowed,
                len(attacks),
                sum(a.get("stars", 0) for a in attacks)
            ))

        db_archive.archive_war(
            db, war_id, war, now()
        )

    save_stories(war_id, war, war_type, clan_tag)

    return True


def save_stories(war_id, war, war_type, clan_tag):
    # A story problem must never stop a war from being saved.
    if war.get("state") not in ("inWar", "warEnded"):
        return

    try:
        import newsroom
        newsroom.scan(war_id, war, war_type, clan_tag)
    except Exception as exc:
        log.warning("Newsroom stories skipped: %s", exc)


def save_giveaway(winner, members, requested_by):
    import bot_store

    with bot_store.connect() as db:
        db.execute("""
            INSERT INTO giveaways (
                created_at, method, winner_tag,
                winner_name, eligible_count,
                eligible_json, requested_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            now(),
            "random",
            winner["tag"],
            winner["name"],
            len(members),
            json.dumps(members),
            str(requested_by)
        ))


async def collect_wars(coc_get, clan_tag):
    prepare()
    tag = quote(clan_tag, safe="")

    try:
        war = await coc_get(f"clans/{tag}/currentwar")
        save_war(war, clan_tag, "Regular")
        record_check("Regular", True, war.get("state", "Unknown"))

    except Exception as exc:
        record_check("Regular", False, str(exc))
        log.warning("Regular war check: %s", exc)

    try:
        group = await coc_get(
            f"clans/{tag}/currentwar/leaguegroup"
        )
    except Exception as exc:
        record_check("CWL", False, str(exc))
        return

    season_id = None

    try:
        season_id = cwl_archive.save_group(group, clan_tag)
    except Exception:
        log.exception("CWL group archive failed")

    failures = 0
    archive_failures = 0

    for round_number, round_data in enumerate(
        group.get("rounds", []), 1
    ):
        for war_tag in round_data.get("warTags", []):
            if war_tag == "#0":
                continue

            try:
                war = await coc_get(
                    f"clanwarleagues/wars/{quote(war_tag, safe='')}"
                )
                if season_id:
                    try:
                        cwl_archive.save_war(
                            season_id, round_number, war_tag, war
                        )
                    except Exception:
                        archive_failures += 1
                        log.exception("CWL archive failed")

                save_war(war, clan_tag, "CWL", war_tag)

            except Exception as exc:
                failures += 1
                log.warning("CWL war check: %s", exc)

            await asyncio.sleep(0.15)

    if season_id:
        try:
            standings = cwl_archive.calculate_standings(
                season_id, failures + archive_failures
            )

            record_check(
                "CWL League Archive",
                failures == 0 and archive_failures == 0,
                f"{len(standings)} clans; "
                f"{failures} request failures; "
                f"{archive_failures} archive failures"
            )

        except Exception as exc:
            log.exception("CWL standings calculation failed")
            record_check("CWL League Archive", False, str(exc))
    else:
        record_check(
            "CWL League Archive", False,
            "Group archive unavailable"
        )

    record_check("CWL", failures == 0,
                 f"{failures} war requests failed")


async def collect_players(coc_get, clan_tag):
    prepare()
    roster = await coc_get(
        f"clans/{quote(clan_tag, safe='')}/members"
    )

    progression_failures = 0
    progression_count = 0
    upgrades_detected = 0
    progression_ready = False

    try:
        with connect() as db:
            player_progression.initialize(db)
            player_progression.archive_roster(
                db, clan_tag, roster
            )
        progression_ready = True
    except Exception:
        progression_failures += 1
        log.exception("Progression initialization failed")

    observed_at = now()
    count = 0
    failures = 0

    for member in roster.get("items", []):
        try:
            player = await coc_get(
                f"players/{quote(member['tag'], safe='')}"
            )

            cwl_stars = next(
                (a["value"] for a in
                 player.get("achievements", [])
                 if a["name"] == "War League Legend"),
                None
            )

            with connect() as db:
                db.execute("""
                    INSERT OR REPLACE INTO player_snapshots
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    player["tag"],
                    player["name"],
                    observed_at,
                    player.get("warStars"),
                    cwl_stars
                ))

            count += 1

            if progression_ready:
                try:
                    with connect() as db:
                        upgrades = player_progression.archive_player(
                            db, player
                        )
                    upgrades_detected += upgrades
                    progression_count += 1
                except Exception:
                    progression_failures += 1
                    log.exception(
                        "Player progression archive failed"
                    )

        except Exception as exc:
            failures += 1
            log.warning("Player snapshot failed: %s", exc)

        await asyncio.sleep(0.15)

    record_check(
        "Players",
        failures == 0 and count > 0,
        f"Saved {count} profiles; {failures} failed"
    )

    record_check(
        "Player Progression",
        progression_failures == 0
        and failures == 0
        and progression_count > 0,
        f"Archived {progression_count} profiles; "
        f"{upgrades_detected} upgrades detected; "
        f"{progression_failures} archive failures; "
        f"{failures} request or snapshot failures"
    )

    log.info(
        "Player progression: %s profiles; %s upgrades; "
        "%s archive failures",
        progression_count,
        upgrades_detected,
        progression_failures
    )

    return count


def status():
    with connect() as db:
        wars = db.execute(
            "SELECT COUNT(*) FROM wars"
        ).fetchone()[0]

        completed = db.execute(
            "SELECT COUNT(*) FROM wars WHERE state='warEnded'"
        ).fetchone()[0]

        players = db.execute(
            "SELECT COUNT(DISTINCT player_tag) FROM player_snapshots"
        ).fetchone()[0]

        checks = db.execute("""
            SELECT checked_at, category, success, detail
            FROM tracking_checks
            WHERE id IN (
                SELECT MAX(id) FROM tracking_checks
                GROUP BY category
            )
            ORDER BY category
        """).fetchall()

    import bot_store

    with bot_store.connect() as db:
        giveaways = db.execute(
            "SELECT COUNT(*) FROM giveaways"
        ).fetchone()[0]

    return wars, completed, players, giveaways, checks


def prepare():
    """Core's collectors call this. Importing this file no longer changes the database."""
    initialize()
    db_archive.migrate(DB_PATH)
    cwl_archive.initialize()
