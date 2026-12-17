import unittest,tempfile,sqlite3,json,copy
from pathlib import Path
from datetime import datetime,timezone
from player_war_intelligence import FAMILY, HOME, project
from player_war_gateway import decode,query,encode
from family_directory import roster,directory,seasons
from regular_history import player_history,history
from test_player_war import SEASON,A,O
import test_player_war as cwl_fixture
from test_unified import fixture

class Expansion(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name);self.db=self.base/'clan.db'
        self.arch=self.base/'regular_wars'; self.arch.mkdir();(self.arch/'observations').mkdir()
        self.f=cwl_fixture.Tests();self.f.setUp();self.addCleanup(self.f.tearDown)
        self.f.db.executescript('CREATE TABLE wars(war_id,raw_json,updated_at,end_time); CREATE TABLE clan_roster_history(clan_tag,observed_at,raw_json,member_count); CREATE TABLE family_clans(clan_tag,observed_at,raw_json);')
    def cwl(self,clan):
        self.f.g['clans'][0]['tag']=clan;self.f.w['clan']['tag']=clan
        r=self.f.query(clan=clan)
        dst=sqlite3.connect(self.db);self.f.db.backup(dst);dst.close()
        return r
    def regular(self,clan,filename=None,added=None):
        w=fixture();w['clan']['tag']=clan
        if added:w.update(added)
        (self.arch/'observations'/(filename or clan[1:]+'-final.json')).write_text(json.dumps(dict(clan_tag=clan,observed_at='2026-12-02T01:00:00Z',raw=w)))
    def family_roster(self,clan,items):
        p=self.base/'family';p.mkdir(exist_ok=True)
        with sqlite3.connect(p/'players.db') as db:
            db.execute('CREATE TABLE IF NOT EXISTS roster_history(clan_tag,observed_at,raw_json)')
            db.execute('INSERT INTO roster_history VALUES(?,?,?)',(clan,datetime.now(timezone.utc).isoformat(),json.dumps(items)))
    def test_cwl_all_four(self):
        # Each fixture is an independent clan group with a different clan identity.
        for clan in FAMILY:
            with self.subTest(clan=clan):
                f=cwl_fixture.Tests();f.setUp()
                try:
                    f.g['clans'][0]['tag']=clan;f.w['clan']['tag']=clan
                    r=f.query(clan=clan);p=r['players'][0];self.assertEqual(r['clan_tag'],clan)
                    self.assertEqual(p['higher_th_triples'],1);self.assertEqual(p['net_new_stars'],3)
                    self.assertEqual(p['rounds'][0]['attacks'][0]['attacker_name'],'Blaze')
                finally:f.tearDown()
    def test_regular_all_four(self):
        self.cwl(HOME)
        for c in FAMILY:self.regular(c)
        for c in FAMILY:
            r=player_history(self.db,SEASON,A,directory=self.arch,clan=c)
            self.assertEqual(r['clan_tag'],c);self.assertEqual(r['players'][0]['attack_stars'],5)
            self.assertEqual(r['validated_finalized_wars'],1)
    def test_wrong_filename_scope(self):
        self.regular(FAMILY[1],FAMILY[2][1:]+'-wrong.json')
        self.assertFalse(history(self.db,self.arch,(FAMILY[2],))['wars'])
    def test_final_identity(self):
        c=FAMILY[1];self.regular(c)
        self.regular(c,c[1:]+'-second.json',dict(endTime='20261202T003000.000Z'))
        self.assertEqual(player_history(self.db,SEASON,directory=self.arch,clan=c)['validated_finalized_wars'],0)
    def test_directory_former_and_current_only(self):
        c=FAMILY[1];self.cwl(c);self.family_roster(c,[dict(tag='#ZZZ',name='New')])
        r=directory(self.db,c,'CWL',SEASON,self.arch);p={p['player_tag']:p for p in r['players']}
        self.assertTrue(p[A]['historical_participation']);self.assertFalse(p[A]['observed_roster_membership'])
        self.assertIsNone(p['#ZZZ']['historical_participation']);self.assertTrue(p['#ZZZ']['observed_roster_membership'])
    def test_roster_invalid(self):
        c=FAMILY[1];self.family_roster(c,[dict(tag=A,name='a'),dict(tag=A,name='b')])
        self.assertEqual(roster(self.db,c)['roster_status'],'UNAVAILABLE')
    def test_roster_unknown_not_absent(self):
        c=FAMILY[1];self.cwl(c);r=directory(self.db,c,'CWL',SEASON,self.arch)
        self.assertIsNone(r['players'][0]['observed_roster_membership'])
    def test_seasons_cwl_scope(self):
        c=FAMILY[1];self.cwl(c);r=seasons(self.db,c,'CWL',self.arch)
        self.assertEqual(r['latest_finalized_season'],SEASON);self.assertEqual(r['seasons'][0]['validated_finalized_wars'],1)
        self.assertEqual(seasons(self.db,FAMILY[2],'CWL',self.arch)['seasons'],[])
    def test_seasons_regular(self):
        c=FAMILY[1];self.regular(c);r=seasons(self.db,c,'REGULAR',self.arch)
        self.assertEqual(r['latest_validated_season'],SEASON);self.assertIsNone(r['latest_finalized_season'])
    def test_private_log_not_no_cwl(self):
        c=FAMILY[1];self.cwl(c)
        with sqlite3.connect(self.db) as db:db.execute('INSERT INTO family_clans VALUES(?,?,?)',(c,'2026-12-10T00:00:00Z',json.dumps(dict(tag=c,isWarLogPublic=False))))
        r=seasons(self.db,c,'CWL',self.arch);self.assertFalse(r['war_log_public']);self.assertEqual(r['latest_finalized_season'],SEASON)
    def test_new_requests(self):
        for op,extra in [('current_roster',{}),('season_list',dict(war_type='CWL')),('player_directory',dict(war_type='CWL',season=SEASON))]:
            req=dict(schema_version=1,operation=op,clan_tag=FAMILY[1],**extra)
            self.assertEqual(decode(encode(req).strip()),req)
            for bad in (dict(req,clan_tag=O),dict(req,sql='SELECT 1'),dict(req,player_tag=A)):
                with self.assertRaises(ValueError):decode(encode(bad).strip())
    def test_gateway_family(self):
        c=FAMILY[1];self.cwl(c);r=query(dict(schema_version=1,operation='player_history',clan_tag=c,war_type='CWL',season=SEASON,player_tag=A),self.db)
        self.assertEqual(r['players'][0]['player_tag'],A);self.assertEqual(r['clan_tag'],c)
