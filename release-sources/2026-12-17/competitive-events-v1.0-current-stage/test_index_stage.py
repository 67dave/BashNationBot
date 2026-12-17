import unittest,tempfile,sqlite3,json
from pathlib import Path
from index_stage import DDL,run,project,HOME
from test_unified import fixture
class Index(unittest.TestCase):
    def test_live(self):
        w=fixture();w['state']='inWar';r=project(w,HOME,'2026-12-01T12:00:00Z');self.assertEqual(r['status'],'validated_live_observation');self.assertTrue(r['perfect_score_achieved']);self.assertEqual(r['remaining_attacks']['opponent'],1)
    def test_invalid(self):
        w=fixture();w['clan']['stars']=4;r=project(w,HOME,'2026-12-02T01:00:00Z');self.assertIsNone(r['perfect_score_achieved'])
    def test_identity(self):
        w=fixture();a=project(w,HOME,'2026-12-02T01:00:00Z');w['endTime']='20261202T003000.000Z';b=project(w,HOME,'2026-12-02T01:00:00Z');self.assertEqual(a['war_id'],b['war_id'])
    def test_incremental(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);src=p/'source.db';s=sqlite3.connect(src);s.execute('CREATE TABLE wars(war_id,raw_json,updated_at,end_time)');s.commit();s.close();folder=p/'observations';folder.mkdir();f=folder/(HOME[1:]+'-a.json');w=fixture();w['state']='inWar';f.write_text(json.dumps(dict(clan_tag=HOME,raw=w,observed_at='2026-12-01T12:00:00Z')));db=sqlite3.connect(':memory:');db.executescript(DDL);a=run(db,src,p);b=run(db,src,p);self.assertEqual((a['processed'],b['processed'],b['reused'],b['payload_bytes_read']),(1,0,1,0));w['endTime']='20261202T003000.000Z';w['state']='warEnded';f.write_text(json.dumps(dict(clan_tag=HOME,raw=w,observed_at='2026-12-02T01:00:00Z')));c=run(db,src,p);self.assertEqual(c['war_count'],1);self.assertEqual(c['wars'][0]['schedule_revision_count'],1);self.assertEqual(c['wars'][0]['status'],'validated_final');db.close()
