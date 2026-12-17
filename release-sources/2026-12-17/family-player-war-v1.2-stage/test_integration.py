import unittest,tempfile,json,sqlite3
from pathlib import Path
from test_unified import fixture
from regular_history import history,player_history,HOME
from player_war_gateway import decode
class Integration(unittest.TestCase):
 def test_history(self):
    with tempfile.TemporaryDirectory() as d:
      p=Path(d);db=p/'db';c=sqlite3.connect(db);c.execute('CREATE TABLE wars(war_id,raw_json,updated_at,end_time)');c.commit();c.close();w=fixture();r=dict(clan_tag=HOME,raw=w,observed_at='2026-12-02T00:01:00+00:00');(p/(HOME[1:]+'-latest.json')).write_text(json.dumps(r));(p/'observations').mkdir();(p/'observations'/(HOME[1:]+'-1.json')).write_text(json.dumps(r));h=history(db,p,(HOME,));self.assertEqual(len(h['wars']),1);self.assertEqual(h['wars'][0]['status'],'validated_final');self.assertEqual(player_history(db,'2026-12','#AAA',directory=p)['players'][0]['net_new_stars'],3)
      w['clan']['stars']=4;(p/'observations'/(HOME[1:]+'-2.json')).write_text(json.dumps(r));self.assertEqual(history(db,p,(HOME,))['wars'][0]['status'],'unverified')
 def test_scope(self):
    r=dict(schema_version=1,operation='player_history',war_type='REGULAR',season='2026-12',clan_tag=HOME,player_tag='#AAA');self.assertEqual(decode(json.dumps(r).encode()),r);r['clan_tag']='#CCC';self.assertRaises(ValueError,decode,json.dumps(r).encode())
