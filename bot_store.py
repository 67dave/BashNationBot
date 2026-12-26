"""The Discord bot's own database: channels, sent messages, giveaways, player links, replays.

Core's facts stay in clan.db. The bot can read them here as `core.<table>` but cannot
change them. Nothing in this file creates the database: bot_move.py does that once, with
the bot stopped. If it is missing the bot stops loudly instead of starting from empty
tables, because empty "already sent" lists would make it repeat old announcements.
"""
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PATH = ROOT / 'data/discord/bot.db'
CORE = ROOT / 'data/clan.db'
READY = 'moved_at'
TABLES = (
    'achievement_channels', 'achievement_delivery',
    'commentary_channels', 'commentary_events', 'commentary_progress',
    'summary_channels', 'summary_events',
    'live_channels', 'live_events', 'live_progress',
    'family_feed_channels', 'family_feed_progress',
    'daily_news_channels', 'daily_news_editions',
    'giveaway_events', 'giveaway_entries', 'giveaway_draws', 'giveaway_audit',
    'giveaway_channels', 'giveaway_publications', 'giveaway_automation', 'giveaways',
    'identity_guests', 'identity_history', 'identity_links', 'identity_requests',
    'replay_channels', 'replay_library', 'replay_requests',
)


class NotReady(RuntimeError):
    pass


def _open(mode, timeout):
    if not PATH.is_file():
        raise NotReady(f'{PATH} is missing. Restore it before starting the bot.')
    db = sqlite3.connect(f'{PATH.as_uri()}?mode={mode}', uri=True, timeout=timeout)
    try:
        row = db.execute('SELECT value FROM bot_store WHERE name=?', (READY,)).fetchone()
    except sqlite3.OperationalError as error:
        if 'no such table' not in str(error):       # busy, for example: let the caller retry
            db.close()
            raise
        row = None
    if not row:
        db.close()
        raise NotReady(f'{PATH} was never finished. Restore it before starting the bot.')
    return db


def connect(timeout=30, core=False):
    """Read and write the bot's tables. core=True adds read-only access to Core as `core.<table>`."""
    db = _open('rw', timeout)
    if core:
        db.execute('ATTACH ? AS core', (CORE.as_uri() + '?mode=ro',))
    return db


def read(timeout=30):
    """Read only, for reports that run outside the bot."""
    return _open('ro', timeout)
