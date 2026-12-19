"""Aggregate source coverage only. No player names, tags or raw payloads emitted."""
import json, sqlite3, time
from pathlib import Path
from contextlib import closing
ROOT=Path('/opt/bash-nation-bot/data')
FAMILY=('#YOURCLANTAG','#FAMILYCLAN_2','#FAMILYCLAN_3','#FAMILYCLAN_4')
SOURCES=(
    ('clan.db', 'clan_roster_history', 'observed_at'),
    ('clan.db', 'family_clans', 'observed_at'),
    ('family/players.db','clan_history','observed_at'),
    ('family/players.db','roster_history','observed_at'),
    ('family/players.db','player_history','observed_at'),
    ('family/players.db','collection_checks','observed_at'),
    ('family/players.db','upgrades','detected_at'),
)

def coverage(root=ROOT):
    out={tag:{} for tag in FAMILY}
    for sub,table,col in SOURCES:
        # Identifier names are fixed in SOURCES; clan values parameterized.
        key=sub+':'+table
        try:
            with closing(sqlite3.connect((root/sub).resolve().as_uri()+'?mode=ro',uri=True,timeout=2)) as db:
                db.execute('PRAGMA query_only=ON')
                deadline=time.monotonic()+3
                db.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
                db.execute('BEGIN')
                for tag in FAMILY:
                    count,first,last=db.execute(
                        f'SELECT count(*),min({col}),max({col}) FROM {table} WHERE clan_tag=?',(tag,)).fetchone()
                    out[tag][key]={'status':'OBSERVATIONS_PRESENT' if count else 'NO_RETAINED_ROWS',
                                   'rows':count,'first_observation':first,'last_observation':last}
        except (OSError,sqlite3.Error):
            for tag in FAMILY:
                out[tag][key]={'status':'UNAVAILABLE','rows':None,'first_observation':None,'last_observation':None}
    return out
if __name__=='__main__':
    print(json.dumps(coverage(),sort_keys=True))
