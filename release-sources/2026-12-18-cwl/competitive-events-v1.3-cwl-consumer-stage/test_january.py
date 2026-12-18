import copy,json,os,sqlite3,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from cwl_stage import ingest
from index_stage import project,run
from durable import init,collect,ledger_page,chronology, generation
from live_stage import candidates
from coverage_stage import cwl_report,regular_report,save_reports
from consumer_stage import exchange
from test_perfect_stage import create_source,cwlfinal,fixture,HOME
from regular_history import CLANS
from ledger import encode
UTC=timezone.utc
OBS='2026-12-01T12:00:00Z'
FINAL='2026-12-02T01:00:00Z'

def livewar():
    w=cwlfinal();w['state']='inWar'
    w['opponent']['members'][0]['attacks']=[]
    w['opponent'].update(attacks=0,stars=0,destructionPercentage=0)
    return w

def project_cwl(w,obs=OBS):
    return project(w,HOME,obs,war_type='CWL',war_tag='#WAR1',season='2026-12',round_number=1,allow_live_cwl=True)

class JanuaryProjection(unittest.TestCase):
    def test_live_opt_in_only(self):
        w=livewar()
        with self.assertRaises(ValueError):project(w,HOME,OBS,war_type='CWL',war_tag='#WAR1',season='2026-12',round_number=1)
        r=project_cwl(w);self.assertEqual(r['status'],'validated_live_observation')
        self.assertEqual(r['remaining_attacks'],{'own':0,'opponent':1})
    def test_higher_th_and_perfect(self):
        r=project_cwl(livewar());e={x['event_type']:x for x in candidates(r)}
        self.assertEqual(e['higher_th_triple']['attacker_th'],17)
        self.assertEqual(e['higher_th_triple']['defender_th'],19)
        self.assertEqual(e['perfect_war_completion_attack']['net_stars'],3)
        self.assertTrue(all(x['actual_event_time'] is None and not x['delivery_eligible'] for x in e.values()))
        self.assertNotIn('war_result',e)
    def test_live_to_final_stable_event_ids(self):
        a={x['event_type']:x for x in candidates(project_cwl(livewar()))}
        b={x['event_type']:x for x in candidates(project_cwl(cwlfinal(),FINAL))}
        for k in ('perfect_score_reached','perfect_war_completion_attack','higher_th_triple'):
            self.assertEqual(a[k]['event_id'],b[k]['event_id'])
        self.assertEqual(b['war_result']['result'],'draw')
    def test_preparation_no_events(self):
        w=livewar();w['state']='preparation'
        r=project_cwl(w,'2026-11-30T12:00:00Z')
        self.assertEqual(r['status'],'observed_not_validated');self.assertFalse(candidates(r))
    def test_stale_live_after_deadline_invalid(self):
        self.assertEqual(project_cwl(livewar(),FINAL)['status'],'unverified')
    def test_attack_fact_regression(self):
        a=project_cwl(livewar());b=project_cwl(cwlfinal(),FINAL)
        b['attack_facts'][0][3]=2
        self.assertEqual(chronology([a,b])[1],'ATTACK_EVIDENCE_REGRESSION')
    def test_unknown_th_no_award(self):
        w=livewar();del w['clan']['members'][0]['townhallLevel']
        self.assertNotIn('higher_th_triple',{x['event_type'] for x in candidates(project_cwl(w))})

class Integrated(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name);self.source=self.p/'source.db'
        self.src=create_source(self.source)
        self.path=self.p/'stage.db';self.db=sqlite3.connect(self.path);init(self.db)
        self.archive=self.p/'regular';(self.archive/'observations').mkdir(parents=True)
    def tearDown(self):self.src.close();self.db.close();self.tmp.cleanup()
    def set_war(self,w,obs):
        self.src.execute('UPDATE family_wars SET raw_json=?,observed_at=?',(encode(w),obs))
        self.src.execute('UPDATE family_groups SET observed_at=?',(obs,));self.src.commit()
    def ingest(self):return ingest(self.db,self.source,'2026-12',include_live=True)
    def test_live_then_final_revisions(self):
        self.set_war(livewar(),OBS);self.assertEqual(self.ingest()['counts']['inserted_evidence'],1)
        n=collect(self.db)['inserted'];self.assertGreaterEqual(n,3)
        self.set_war(cwlfinal(),FINAL);self.ingest();r=collect(self.db)
        self.assertEqual(r['conflicting_wars'],0);self.assertGreater(r['inserted'],0)
        es=ledger_page(self.db,HOME)['events']
        self.assertEqual(sum(e['event_type']=='higher_th_triple' for e in es),1)
        self.assertEqual(sum(e['event_type']=='perfect_war_completion_attack' for e in es),1)
        self.assertEqual(sum(e['event_type']=='war_result' for e in es),1)
    def test_enrich_existing_final_without_duplicate_or_conflict(self):
        ingest(self.db,self.source,'2026-12');collect(self.db)
        before={e['event_id']:(e['revision'],e['recorded_at']) for e in ledger_page(self.db,HOME)['events']}
        self.ingest();r=collect(self.db)
        self.assertEqual(r['conflicting_wars'],0)
        self.assertEqual(self.db.execute('SELECT count(*) FROM evidence').fetchone()[0],2)
        after={e['event_id']:(e['revision'],e['recorded_at']) for e in ledger_page(self.db,HOME)['events']}
        self.assertTrue(all(after[k]==v for k,v in before.items()))
        self.assertEqual(r['inserted'],1)
        self.ingest();self.assertEqual(collect(self.db)['inserted'],0)
    def test_enriched_simultaneous_conflict_not_hidden(self):
        a=project_cwl(livewar());b=copy.deepcopy(a);b['attack_facts'][0][3]=2
        self.assertEqual(chronology([a,b])[1],'SIMULTANEOUS_CONFLICT')
    def test_identical_live_payload_reused(self):
        w=livewar();self.set_war(w,OBS);self.ingest();collect(self.db)
        self.set_war(w,'2026-12-01T12:05:00Z')
        x=self.ingest();self.assertEqual(x['counts']['unchanged_live_reused'],1)
        self.assertEqual(self.db.execute('SELECT count(*) FROM evidence').fetchone()[0],1)
        self.assertEqual(collect(self.db)['inserted'],0)
    def test_dedicated_source_ahead(self):
        self.set_war(livewar(),OBS)
        self.src.execute('INSERT INTO cwl_seasons VALUES(?,?,?)',('a','2026-12',HOME))
        self.src.execute('INSERT INTO cwl_wars VALUES(?,?,?,?,?)',('a','#WAR1',1,FINAL,encode(cwlfinal())));self.src.commit()
        x=self.ingest();self.assertEqual(x['counts']['home_source_ahead_skipped'],1)
        self.assertEqual(collect(self.db)['inserted'],0)
    def test_later_live_after_dedicated_final_blocked(self):
        # A final before its own deadline is inconsistent; neither source should issue a new event.
        self.set_war(livewar(),OBS)
        self.src.execute('INSERT INTO cwl_seasons VALUES(?,?,?)',('a','2026-12',HOME))
        self.src.execute('INSERT INTO cwl_wars VALUES(?,?,?,?,?)',('a','#WAR1',1,'2026-12-01T11:00:00Z',encode(cwlfinal())));self.src.commit()
        self.assertEqual(self.ingest()['counts']['blocked_wars'],1)
        self.assertEqual(collect(self.db)['inserted'],0)
    def test_coverage_rounds_and_future_season(self):
        self.ingest();collect(self.db)
        r=cwl_report(self.source,self.db,'2026-12')[HOME]
        self.assertEqual(r['expected_rounds'],1);self.assertEqual(r['validated_final_rounds'],1)
        self.assertEqual(r['observed_rounds'][0]['remaining_attacks'],{'own':0,'opponent':0})
        self.assertIsNone(r['season_outcome'])
        blank=cwl_report(self.source,self.db,'2027-01')[HOME]
        self.assertEqual(blank['group_status'],'GROUP_NOT_OBSERVED');self.assertIsNone(blank['expected_rounds'])
    def test_placeholder_round(self):
        g={'season':'2026-12','clans':[{'tag':HOME},{'tag':'#CCC'}],'rounds':[{'warTags':['#0']}]}
        self.src.execute('UPDATE family_groups SET raw_json=?',(encode(g),));self.src.execute('DELETE FROM family_wars');self.src.commit()
        r=cwl_report(self.source,self.db,'2026-12')[HOME]
        self.assertEqual(r['observed_rounds'][0]['status'],'SCHEDULE_PLACEHOLDER')
    def test_live_report_stale_withholds_remaining(self):
        self.set_war(livewar(),OBS);self.ingest();collect(self.db)
        r=cwl_report(self.source,self.db,'2026-12')[HOME]['observed_rounds'][0]
        self.assertEqual(r['status'],'VALIDATED_LIVE_OBSERVATION');self.assertIsNone(r['remaining_attacks'])
    def test_group_ambiguity(self):
        self.src.execute("INSERT INTO family_groups SELECT 'group2',season,observed_at,raw_json FROM family_groups")
        self.src.commit();r=self.ingest();self.assertEqual(r['counts']['blocked_wars'],1)
        self.assertEqual(cwl_report(self.source,self.db,'2026-12')[HOME]['group_status'],'AMBIGUOUS_GROUPS')
    def test_regular_expanded_window_and_recent_finals(self):
        w=fixture();f=encode(dict(clan_tag=HOME,observed_at=FINAL,raw=w))
        for i in range(251):(self.archive/'observations'/(HOME[1:]+'-%04d.json'%i)).write_text(f)
        a=run(self.db,self.source,self.archive,persistent=True,per_clan_limit=350);collect(self.db)
        self.assertEqual(a['processed'],251);self.assertFalse(a['warnings'])
        r=regular_report(self.source,self.db,self.archive)[HOME]
        self.assertEqual(r['collector_observation_files'],251);self.assertFalse(r['selection_truncated'])
        self.assertEqual(r['validated_final_perspectives'],1);self.assertEqual(len(r['recent_validated_finals']),1)
    def test_history_count_not_confused_with_complete_coverage(self):
        self.src.execute('CREATE TABLE family_war_history(war_tag,fingerprint,observed_at,raw_json)')
        self.src.execute('INSERT INTO family_war_history VALUES(?,?,?,?)',('#WAR1','x',OBS,encode(livewar())));self.src.commit()
        r=cwl_report(self.source,self.db,'2026-12')[HOME]
        self.assertEqual(r['source_scan_diagnostics']['historical_observation_rows'],1)
        self.assertEqual(r['coverage'],'SOURCE_ARCHIVE_PARTIAL')
    def test_complete_socketpair_smoke_all_scopes(self):
        from january_stage import smoke
        self.ingest();collect(self.db)
        save_reports(self.path,self.source,self.archive,['2026-12','2027-01'])
        self.assertEqual(len(smoke(self.path,['2026-12','2027-01'])),16)
    def test_authenticated_read_only_consumer(self):
        self.ingest();collect(self.db);save_reports(self.path,self.source,self.archive,['2026-12'])
        q=dict(schema_version=1,operation='cwl_season_status',clan_tag=HOME,season='2026-12')
        allow={os.getuid():{HOME}}
        before=self.path.read_bytes()
        self.assertTrue(exchange(self.path,q,allow)['ok'])
        self.assertEqual(exchange(self.path,q,{})['error'],'UNAUTHORIZED')
        self.assertEqual(exchange(self.path,dict(q,clan_tag=CLANS[1]),allow)['error'],'UNAUTHORIZED')
        self.assertEqual(exchange(self.path,dict(q,sql='SELECT 1'),allow)['error'],'INVALID_REQUEST')
        self.assertEqual(exchange(self.path,dict(q,season='2026-13'),allow)['error'],'INVALID_REQUEST')
        p=dict(schema_version=1,operation='ledger_events',clan_tag=HOME,limit=1)
        a=exchange(self.path,p,allow);self.assertTrue(a['has_more'])
        b=exchange(self.path,dict(p,after=a['next_cursor'],generation=a['generation']),allow)
        self.assertGreater(b['events'][0]['sequence'],a['next_cursor'])
        self.assertEqual(exchange(self.path,dict(p,after=a['next_cursor']),allow)['error'],'CURSOR_GENERATION_MISMATCH')
        self.assertEqual(exchange(self.path,dict(p,operation='competitive_events'),allow)['error'],'INVALID_REQUEST')
        self.assertEqual(before,self.path.read_bytes())
if __name__=='__main__':unittest.main()
