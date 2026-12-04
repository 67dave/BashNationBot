import sqlite3
import json
from pathlib import Path
from datetime import datetime, timezone

DB_PATH = Path(__file__).resolve().parent / "data/clan.db"


def now():
    return datetime.now(timezone.utc).isoformat()


def connect():
    db = sqlite3.connect(DB_PATH, timeout=15)
    db.row_factory = sqlite3.Row
    return db


def normalize_tag(tag):
    tag = tag.strip().upper().replace("O", "0")
    tag = "#" + tag.lstrip("#")

    if not 3 <= len(tag) <= 16:
        raise ValueError("Invalid player tag.")

    if any(c not in "0289PYLQGRJCUV"
           for c in tag[1:]):
        raise ValueError("Invalid player tag.")

    return tag


def initialize():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS identity_links (
            guild_id TEXT NOT NULL,
            player_tag TEXT NOT NULL,
            discord_id TEXT NOT NULL,
            linked_at TEXT NOT NULL,
            linked_by TEXT NOT NULL,
            PRIMARY KEY (guild_id, player_tag)
        );

        CREATE TABLE IF NOT EXISTS identity_requests (
            guild_id TEXT NOT NULL,
            player_tag TEXT NOT NULL,
            discord_id TEXT NOT NULL,
            requested_at TEXT NOT NULL,
            PRIMARY KEY (
                guild_id, player_tag, discord_id
            )
        );

        CREATE TABLE IF NOT EXISTS identity_guests (
            guild_id TEXT NOT NULL,
            discord_id TEXT NOT NULL,
            reason TEXT NOT NULL,
            approved_at TEXT NOT NULL,
            approved_by TEXT NOT NULL,
            PRIMARY KEY (guild_id, discord_id)
        );

        CREATE TABLE IF NOT EXISTS identity_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            event TEXT NOT NULL,
            player_tag TEXT,
            discord_id TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            detail TEXT
        );
        """)


def roster(clan_tag):
    with connect() as db:
        row = db.execute("""
            SELECT raw_json
            FROM clan_roster_history
            WHERE clan_tag = ?
            ORDER BY observed_at DESC
            LIMIT 1
        """, (clan_tag,)).fetchone()

    if not row:
        raise ValueError("No archived clan roster.")

    raw = json.loads(row["raw_json"])

    if isinstance(raw, list):
        members = raw
    elif isinstance(raw, dict):
        members = raw.get("items")
        if members is None:
            members = raw.get("memberList")
        if members is None:
            members = raw.get("members")
    else:
        members = None

    if not isinstance(members, list):
        raise ValueError("Unsupported roster format.")

    return {
        m["tag"]: m
        for m in members
        if isinstance(m, dict) and "tag" in m
    }


def resolve(clan_tag, value):
    members = roster(clan_tag)
    value = value.strip()

    if value.startswith("#"):
        tag = normalize_tag(value)
        if tag in members:
            return members[tag]

    matches = [
        m for m in members.values()
        if m.get("name", "").casefold()
        == value.casefold()
    ]

    if len(matches) == 1:
        return matches[0]

    if len(matches) > 1:
        raise ValueError(
            "Multiple matching players. Use a player tag."
        )

    raise ValueError(
        "Player not found in the latest clan roster."
    )


def history(db, guild, event, tag, user, actor,
            detail=""):
    db.execute("""
        INSERT INTO identity_history (
            guild_id, event, player_tag,
            discord_id, actor_id, created_at, detail
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        str(guild), event, tag, str(user),
        str(actor), now(), detail
    ))


def request(guild, tag, user):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")

        existing = db.execute("""
            SELECT discord_id
            FROM identity_links
            WHERE guild_id=? AND player_tag=?
        """, (str(guild), tag)).fetchone()

        if existing:
            raise ValueError(
                "This account is already linked."
            )

        result = db.execute("""
            INSERT OR IGNORE INTO identity_requests
            VALUES (?, ?, ?, ?)
        """, (str(guild), tag, str(user), now()))

        if not result.rowcount:
            raise ValueError(
                "You already requested this link."
            )

        history(db, guild, "requested",
                tag, user, user)


def assign(guild, tag, user, actor,
           require_request=False):
    guild = str(guild)
    user = str(user)
    actor = str(actor)

    with connect() as db:
        db.execute("BEGIN IMMEDIATE")

        existing = db.execute("""
            SELECT discord_id
            FROM identity_links
            WHERE guild_id=? AND player_tag=?
        """, (guild, tag)).fetchone()

        if existing:
            if existing["discord_id"] == user:
                raise ValueError(
                    "This account is already linked "
                    "to this member."
                )
            raise ValueError(
                "This account belongs to another "
                "Discord member. Unlink it first."
            )

        if require_request:
            pending = db.execute("""
                SELECT 1 FROM identity_requests
                WHERE guild_id=? AND player_tag=?
                AND discord_id=?
            """, (guild, tag, user)).fetchone()

            if not pending:
                raise ValueError(
                    "No matching pending request."
                )

        db.execute("""
            INSERT INTO identity_links
            VALUES (?, ?, ?, ?, ?)
        """, (guild, tag, user, now(), actor))

        db.execute("""
            DELETE FROM identity_requests
            WHERE guild_id=? AND player_tag=?
        """, (guild, tag))

        guest = db.execute("""
            DELETE FROM identity_guests
            WHERE guild_id=? AND discord_id=?
        """, (guild, user))

        if guest.rowcount:
            history(db, guild, "guest_removed",
                    None, user, actor,
                    "Clan account linked")

        history(db, guild, "linked",
                tag, user, actor)


def unlink(guild, tag, actor):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")

        row = db.execute("""
            SELECT discord_id FROM identity_links
            WHERE guild_id=? AND player_tag=?
        """, (str(guild), tag)).fetchone()

        if not row:
            raise ValueError("Account is not linked.")

        db.execute("""
            DELETE FROM identity_links
            WHERE guild_id=? AND player_tag=?
        """, (str(guild), tag))

        history(db, guild, "unlinked",
                tag, row["discord_id"], actor)


def guest(guild, user, actor, reason):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")

        linked = db.execute("""
            SELECT 1 FROM identity_links
            WHERE guild_id=? AND discord_id=?
        """, (str(guild), str(user))).fetchone()

        if linked:
            raise ValueError(
                "This member already has linked accounts."
            )

        db.execute("""
            INSERT INTO identity_guests
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(guild_id, discord_id)
            DO UPDATE SET
                reason=excluded.reason,
                approved_at=excluded.approved_at,
                approved_by=excluded.approved_by
        """, (
            str(guild), str(user),
            reason[:200], now(), str(actor)
        ))

        history(db, guild, "guest_approved",
                None, user, actor, reason[:200])


def accounts(guild, user):
    with connect() as db:
        return db.execute("""
            SELECT * FROM identity_links
            WHERE guild_id=? AND discord_id=?
            ORDER BY linked_at
        """, (str(guild), str(user))).fetchall()


def links(guild):
    with connect() as db:
        return db.execute("""
            SELECT * FROM identity_links
            WHERE guild_id=?
            ORDER BY player_tag
        """, (str(guild),)).fetchall()


def pending(guild):
    with connect() as db:
        return db.execute("""
            SELECT * FROM identity_requests
            WHERE guild_id=?
            ORDER BY requested_at
        """, (str(guild),)).fetchall()


def guests(guild):
    with connect() as db:
        return db.execute("""
            SELECT * FROM identity_guests
            WHERE guild_id=?
        """, (str(guild),)).fetchall()
