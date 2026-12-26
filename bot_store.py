"""The Discord bot's own database: channels, sent messages, giveaways, player links, replays.

Core's facts stay in clan.db. The bot can read them here as `core.<table>` but cannot
change them. Nothing in this file creates the database: bot_move.py does that once, with
the bot stopped. If it is missing the bot stops loudly instead of starting from empty
tables, because empty "already sent" lists would make it repeat old announcements.
"""
import logging
import sqlite3
from pathlib import Path
from urllib.parse import unquote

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


# ---- Core's data is read-only for the bot ----------------------------------------------
# bot.py calls protect_core() before it loads anything else. From then on every connection
# this process opens to clan.db is read-only, whatever the code asks for. Core's own jobs
# never call it, so they still write as before.
BLOCKED = []                        # changes the bot tried to make and could not
_open_any = sqlite3.connect


class _Guarded(sqlite3.Connection):
    """A read-only connection that says so in the bot's log when something tries to write."""

    def _run(self, call, sql, *args):
        try:
            return call(sql, *args)
        except sqlite3.OperationalError as error:
            if 'readonly' in str(error):
                first = ' '.join(str(sql).split())[:80]
                BLOCKED.append(first)
                logging.getLogger('bot_store').error('BLOCKED: the bot tried to change Core data: %s', first)
            raise

    def execute(self, sql, *args):
        return self._run(super().execute, sql, *args)

    def executemany(self, sql, *args):
        return self._run(super().executemany, sql, *args)

    def executescript(self, sql):
        return self._run(super().executescript, sql)


def _is_core(database):
    name = str(database)
    if name.startswith('file:'):
        name = unquote(name[5:].split('?')[0])
    return bool(name) and name != ':memory:' and Path(name).resolve() == CORE.resolve()


def _connect(database, *args, **kwargs):
    if not isinstance(database, (str, Path)) or not _is_core(database):
        return _open_any(database, *args, **kwargs)
    kwargs.pop('uri', None)
    kwargs['factory'] = _Guarded
    return _open_any(CORE.as_uri() + '?mode=ro', *args, uri=True, **kwargs)


def protect_core():
    sqlite3.connect = _connect


_READS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_TRANSACTION, sqlite3.SQLITE_RECURSIVE, sqlite3.SQLITE_SAVEPOINT}
_ROWS = {sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE}
_MAKES = {sqlite3.SQLITE_CREATE_TABLE, sqlite3.SQLITE_CREATE_INDEX}


def _ai_only(action, first, second, _schema, _source):
    if action in _READS:
        return sqlite3.SQLITE_OK
    name = str(first or '')
    # sqlite_master is touched only by the CREATE ... IF NOT EXISTS lines, which are checked by name.
    if action in _ROWS and (name.startswith('ai_') or name in ('sqlite_sequence', 'sqlite_master')):
        return sqlite3.SQLITE_OK
    if action in _MAKES and name.startswith(('ai_', 'idx_ai_')):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def allow_ai(*modules):
    """AI spending is one total for the bot and the website, so the bot still records its AI use in
    clan.db. These modules can change the ai_ tables and nothing else. Their files are pinned by the
    AI service, so the limit is applied here and not in them."""
    for module in modules:
        timeout = 15 if module.__name__ == 'ai_global_settings' else 10

        def connect(timeout=timeout):
            db = _open_any(CORE, timeout=timeout)
            db.set_authorizer(_ai_only)
            return db
        module.connect = connect
