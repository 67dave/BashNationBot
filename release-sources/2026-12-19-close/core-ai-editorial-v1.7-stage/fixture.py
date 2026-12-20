"""Fixture-only dependency binding. Never loads a production database or a provider."""
import os, sqlite3, sys, tempfile, types
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
ROOT=Path(__file__).resolve().parent
# Inert game/Discord and HTTP dependencies, only within the test process.
for name in ('aiohttp','discord','commentary','war_intelligence','newsroom_editor','newsroom'):
    sys.modules[name]=types.ModuleType(name)
sys.path.insert(0,str(ROOT/'reference'))
import ai_commentary as ai
import ai_global_settings as gs
import ai_model_config as models
for m in (ai,gs,models):
    assert Path(m.__file__).resolve().parent==ROOT/'reference'
class Fixture:
    def __enter__(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='core-ai-fixture-')
        self.root=Path(self.tmp.name)
        self.db=self.root/'clan.db'
        self.lock=self.root/'gateway.lock'
        self.lock.touch(mode=0o600)
        self.old_paths=(ai.DB_PATH,gs.DB_PATH)
        ai.DB_PATH=gs.DB_PATH=self.db
        self.env=patch.dict(os.environ,{
            'OPENAI_API_KEY':'fixture-only-not-a-provider-key',
            'OPENAI_MODEL':models.DEFAULT_MODEL,
            'AI_COMMENTARY_ENABLED':'true',
            'AI_MONTHLY_BUDGET':'10.00',
            'AI_DAILY_REQUEST_LIMIT':'10'},clear=True)
        self.env.start()
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript((ROOT/'fixture-schema.sql').read_text())
        gs.initialize()
        return self
    def __exit__(self,*exc):
        self.env.stop()
        ai.DB_PATH,gs.DB_PATH=self.old_paths
        self.tmp.cleanup()
    def query(self,sql,args=()):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute(sql,args).fetchall()
    def policy(self,enabled=True,budget='10.00',daily=10):
        return gs.update(enabled,budget,daily,gs.read()['revision'],'fixture','isolated policy test')
