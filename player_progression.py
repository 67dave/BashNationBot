import json
import hashlib

from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc).isoformat()


def encode(data):
    return json.dumps(
        data, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False
    )


def fingerprint(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def initialize(db):

    db.executescript("""
        CREATE TABLE IF NOT EXISTS player_profile_history (
            player_tag TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            raw_json TEXT NOT NULL,
            PRIMARY KEY (player_tag, observed_at)
        );

        CREATE TABLE IF NOT EXISTS player_level_current (
            player_tag TEXT NOT NULL,
            category TEXT NOT NULL,
            village TEXT NOT NULL,
            item TEXT NOT NULL,
            level INTEGER NOT NULL,
            max_level INTEGER,
            observed_at TEXT NOT NULL,
            PRIMARY KEY (
                player_tag, category, village, item
            )
        );

        CREATE TABLE IF NOT EXISTS player_upgrade_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_tag TEXT NOT NULL,
            player_name TEXT,
            category TEXT NOT NULL,
            village TEXT NOT NULL,
            item TEXT NOT NULL,
            previous_level INTEGER NOT NULL,
            new_level INTEGER NOT NULL,
            previous_observation TEXT NOT NULL,
            detected_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS clan_roster_history (
            clan_tag TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            member_count INTEGER NOT NULL,
            fingerprint TEXT NOT NULL,
            raw_json TEXT NOT NULL,
            PRIMARY KEY (clan_tag, observed_at)
        );

        CREATE INDEX IF NOT EXISTS idx_upgrade_player
        ON player_upgrade_history(
            player_tag, detected_at
        );

        CREATE INDEX IF NOT EXISTS idx_upgrade_time
        ON player_upgrade_history(detected_at);
    """)


def extract_levels(player):

    levels = {}

    basic_fields = [
        ("townHallLevel", "Home", "Town Hall"),
        ("townHallWeaponLevel", "Home", "Town Hall Weapon"),
        ("builderHallLevel", "Builder Base", "Builder Hall"),
        ("expLevel", "Account", "Experience Level")
    ]

    for field, village, name in basic_fields:
        level = player.get(field)

        if type(level) is int:
            levels[("progression", village, name)] = (
                level, None
            )

    categories = {
        "troops": "troop",
        "heroes": "hero",
        "spells": "spell",
        "pets": "pet",
        "heroEquipment": "equipment",
        "equipment": "equipment"
    }

    for field, category in categories.items():

        for item in player.get(field, []) or []:

            name = item.get("name")
            level = item.get("level")

            if not name or type(level) is not int:
                continue

            village = item.get("village") or "home"

            levels[(category, village, name)] = (
                level, item.get("maxLevel")
            )

    return levels


def archive_roster(db, clan_tag, roster):

    observed = now()

    raw = encode(roster)
    digest = fingerprint(raw)

    previous = db.execute("""
        SELECT fingerprint FROM clan_roster_history
        WHERE clan_tag=?
        ORDER BY observed_at DESC LIMIT 1
    """, (clan_tag,)).fetchone()

    if not previous or previous[0] != digest:

        db.execute("""
            INSERT INTO clan_roster_history
            VALUES (?, ?, ?, ?, ?)
        """, (
            clan_tag,
            observed,
            len(roster.get("items", [])),
            digest,
            raw
        ))


def archive_player(db, player):

    tag = player["tag"]
    name = player.get("name", tag)
    observed = now()

    raw = encode(player)
    digest = fingerprint(raw)

    previous = db.execute("""
        SELECT fingerprint FROM player_profile_history
        WHERE player_tag=?
        ORDER BY observed_at DESC LIMIT 1
    """, (tag,)).fetchone()

    if not previous or previous[0] != digest:

        db.execute("""
            INSERT INTO player_profile_history
            VALUES (?, ?, ?, ?)
        """, (tag, observed, digest, raw))

    upgrades = 0

    for key, values in extract_levels(player).items():

        category, village, item = key
        level, max_level = values

        old = db.execute("""
            SELECT level, observed_at
            FROM player_level_current
            WHERE player_tag=?
              AND category=?
              AND village=?
              AND item=?
        """, (
            tag, category, village, item
        )).fetchone()

        if old and level > old[0]:

            db.execute("""
                INSERT INTO player_upgrade_history (
                    player_tag,
                    player_name,
                    category,
                    village,
                    item,
                    previous_level,
                    new_level,
                    previous_observation,
                    detected_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                tag,
                name,
                category,
                village,
                item,
                old[0],
                level,
                old[1],
                observed
            ))

            upgrades += 1

        db.execute("""
            INSERT INTO player_level_current
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (
                player_tag, category, village, item
            )
            DO UPDATE SET
                level=excluded.level,
                max_level=excluded.max_level,
                observed_at=excluded.observed_at
        """, (
            tag,
            category,
            village,
            item,
            level,
            max_level,
            observed
        ))

    return upgrades
