import unittest,tempfile,sqlite3,json,hashlib
from pathlib import Path
from unittest.mock import patch
from test_unified import fixture,HOME
from index_stage import project
from live_stage import candidates
from durable import init,collect,ledger_page
from cwl_stage import ingest
from shadow_stage import refresh,recovery_drill,audit

def cwlfinal():
    w=fixture();w['attacksPerMember']=1
    a=w['clan']['members'][0]['attacks'][1];a['order']=1
    w['clan']['members'][0]['attacks']=[a];w['clan']['attacks']=1
    b=w['opponent']['members'][0]['attacks'][0];b.update(order=2,stars=3,destructionPercentage=100)
    w['opponent'].update(stars=3,destructionPercentage=100)
    return w

def create_source(path):
    db=sqlite3.connect(path)
    db.executescript("""
CREATE TABLE wars(war_id,raw_json,updated_at,end_time);
CREATE TABLE family_groups(group_id,season,observed_at,raw_json);
CREATE TABLE family_wars(group_id,season,war_tag,round_number,observed_at,raw_json);
CREATE TABLE cwl_seasons(season_id,season,clan_tag);
CREATE TABLE cwl_wars(season_id,war_tag,round_number,observed_at,raw_json);
CREATE TABLE cwl_attacks(war_tag,attack_order,attacker_tag,defender_tag,attacker_clan,stars,destruction,duration);
""")
    group={'season':'2026-12','clans':[{'tag':HOME},{'tag':'#CCC'}],'rounds':[{'warTags':['#WAR1']}]}
    obs='2026-12-02T01:00:00Z'
    db.execute('INSERT INTO family_groups VALUES(?,?,?,?)',('group','2026-12',obs,json.dumps(group)))
    db.execute('INSERT INTO family_wars VALUES(?,?,?,?,?,?)',('group','2026-12','#WAR1',1,obs,json.dumps(cwlfinal())))
    db.commit();return db

class Perfect(unittest.TestCase):
    def test_regular_net_completion(self):
        w=fixture();row=project(w,HOME,'2026-12-02T01:00:00Z')
        ev={e['event_type']:e for e in candidates(row)}
        self.assertEqual(ev['perfect_war_completion_attack']['net_stars'],1)
        self.assertEqual(ev['perfect_score_reached']['perfect_target'],3)
        self.assertNotIn('opponent_perfect_score_reached',ev)
    def test_opponent_and_double(self):
        w=fixture();w['opponent']['members'][0]['attacks'][0].update(stars=3,destructionPercentage=100)
        w['opponent'].update(stars=3,destructionPercentage=100)
        row=project(w,HOME,'2026-12-02T01:00:00Z');es={e['event_type']:e for e in candidates(row)}
        self.assertEqual(es['opponent_perfect_war_completion_attack']['player_tag'],'#BBB')
        self.assertEqual(es['opponent_perfect_war_completion_attack']['score_after'],[2,3])
        self.assertEqual(es['opponent_perfect_war_completion_attack']['achievement_side'],'opponent')
        self.assertEqual(es['war_result']['result'],'draw')
        self.assertIn('double_perfect_score_reached',es)
        self.assertTrue(all(e['delivery_eligible'] is False for e in es.values()))
    def test_completion_distinct_from_last(self):
        w=fixture()
        w['clan']['members'][0]['attacks'][0].update(stars=3,destructionPercentage=100)
        es={e['event_type']:e for e in candidates(project(w,HOME,'2026-12-02T01:00:00Z'))}
        self.assertEqual(es['perfect_war_completion_attack']['attack_order'],1)
        self.assertEqual(es['final_attack_in_perfect_war']['attack_order'],3)
        self.assertEqual(es['final_attack_in_perfect_war']['net_stars'],0)
    def test_live_not_final(self):
        w=fixture();w['state']='inWar'
        es={e['event_type']:e for e in candidates(project(w,HOME,'2026-12-01T12:00:00Z'))}
        self.assertIn('perfect_war_completion_attack',es)
        self.assertNotIn('final_attack_in_perfect_war',es)
        self.assertNotIn('war_result',es)
    def test_invalid_no_event(self):
        w=fixture();w['clan']['stars']=4
        self.assertFalse(candidates(project(w,HOME,'2026-12-02T01:00:00Z')))
    def test_distinct_ids(self):
        w=cwlfinal();r1=project(w,HOME,'2026-12-02T01:00:00Z',war_type='CWL',war_tag='#WAR1',season='2026-12',round_number=1)
        r2=project(w,HOME,'2026-12-02T01:00:00Z',war_type='CWL',war_tag='#WAR2',season='2026-12',round_number=2)
        self.assertNotEqual(r1['war_id'],r2['war_id'])
        self.assertFalse({e['event_id'] for e in candidates(r1)} & {e['event_id'] for e in candidates(r2)})
    def test_invalid_allowance(self):
        w=cwlfinal();w['attacksPerMember']=2
        self.assertIsNone(project(w,HOME,'2026-12-02T01:00:00Z',war_type='CWL',war_tag='#WAR1',season='2026-12',round_number=1))

class Source(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.p=Path(self.t.name);self.dbpath=self.p/'source.db'
        self.src=create_source(self.dbpath);self.db=sqlite3.connect(':memory:');init(self.db)
        (self.p/'regular'/'observations').mkdir(parents=True)
    def tearDown(self):self.src.close();self.db.close();self.t.cleanup()
    def test_archived_cwl_idempotent(self):
        a=ingest(self.db,self.dbpath,'2026-12');s=collect(self.db)
        b=ingest(self.db,self.dbpath,'2026-12');s2=collect(self.db)
        self.assertEqual(a['counts']['validated_perspectives'],1)
        self.assertEqual(s['inserted'],9)
        self.assertEqual(b['counts']['inserted_evidence'],0);self.assertEqual(s2['inserted'],0)
        es=ledger_page(self.db,HOME)['events']
        self.assertTrue(all(e['war_type']=='CWL' and e['round_number']==1 for e in es))
        self.assertEqual(self.db.execute('SELECT count(*) FROM evidence_sources').fetchone()[0],1)
    def test_schedule_mismatch(self):
        self.src.execute('UPDATE family_wars SET round_number=2');self.src.commit()
        r=ingest(self.db,self.dbpath,'2026-12');self.assertEqual(r['counts']['invalid_rows'],1)
        self.assertEqual(collect(self.db)['inserted'],0)
    def test_conflicting_home_archive(self):
        w=cwlfinal();w['opponent']['members'][0]['attacks'][0].update(stars=2,destructionPercentage=80)
        w['opponent'].update(stars=2,destructionPercentage=80)
        self.src.execute('INSERT INTO cwl_seasons VALUES(?,?,?)',('a','2026-12',HOME))
        self.src.execute('INSERT INTO cwl_wars VALUES(?,?,?,?,?)',('a','#WAR1',1,'2026-12-02T01:00:00Z',json.dumps(w)));self.src.commit()
        r=ingest(self.db,self.dbpath,'2026-12');self.assertEqual(r['counts']['blocked_wars'],1)
        self.assertEqual(collect(self.db)['inserted'],0)
    def test_atomic_and_restore(self):
        path=self.p/'stage-perfect.db';summary=refresh(path,self.dbpath,self.p/'regular','2026-12')
        self.assertEqual(summary['orphan_event_evidence'],0)
        before=hashlib.sha256(path.read_bytes()).hexdigest()
        with patch('shadow_stage.ingest',side_effect=RuntimeError('failure')):
            with self.assertRaises(RuntimeError):refresh(path,self.dbpath,self.p/'regular','2026-12')
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),before)
        self.assertEqual(recovery_drill(path)['old_cursor_rejected'],'PASS')
        self.assertEqual(audit(path)[0]['revisions'],9)
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),before)
    def test_regular_source_evidence(self):
        obs='2026-12-02T01:00:00Z'
        self.src.execute('INSERT INTO wars VALUES(?,?,?,?)',('Regular:'+HOME+':20261202T000000.000Z',json.dumps(fixture()),obs,'20261202T000000.000Z'));self.src.commit()
        path=self.p/'stage-perfect.db';r=refresh(path,self.dbpath,self.p/'regular','2026-12')
        self.assertEqual(r['orphan_event_evidence'],0)
        self.assertEqual(audit(path)[0]['revisions'],14)
        self.assertEqual(refresh(path,self.dbpath,self.p/'regular','2026-12')['ledger']['inserted'],0)
    def test_new_invalid_evidence_holds_prior(self):
        ingest(self.db,self.dbpath,'2026-12');collect(self.db)
        self.src.execute('UPDATE family_wars SET round_number=2');self.src.commit()
        ingest(self.db,self.dbpath,'2026-12');collect(self.db)
        es=ledger_page(self.db,HOME)['events']
        self.assertTrue(es and all(e['war_review_pending'] for e in es))
    def test_wrong_season_no_facts(self):
        r=ingest(self.db,self.dbpath,'2026-11');self.assertEqual(r['counts'].get('validated_perspectives',0),0)
        self.assertEqual(collect(self.db)['inserted'],0)
if __name__=='__main__':unittest.main()
