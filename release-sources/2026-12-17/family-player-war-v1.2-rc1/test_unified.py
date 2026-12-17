import unittest,copy,sqlite3,json
from unified_regular import reconstruct,read_history,HOME

def fixture():
    a={'tag':'#AAA','name':'A','townhallLevel':17,'attacks':[{'order':1,'attackerTag':'#AAA','defenderTag':'#BBB','stars':2,'destructionPercentage':80,'duration':100},{'order':3,'attackerTag':'#AAA','defenderTag':'#BBB','stars':3,'destructionPercentage':100,'duration':90}]}
    b={'tag':'#BBB','name':'B','townhallLevel':19,'attacks':[{'order':2,'attackerTag':'#BBB','defenderTag':'#AAA','stars':2,'destructionPercentage':90,'duration':110}]}
    return dict(state='warEnded',teamSize=1,attacksPerMember=2,startTime='20261201T000000.000Z',endTime='20261202T000000.000Z',clan=dict(tag=HOME,name='Home',members=[a],attacks=2,stars=3,destructionPercentage=100),opponent=dict(tag='#CCC',name='Enemy',members=[b],attacks=1,stars=2,destructionPercentage=90))
class Tests(unittest.TestCase):
    def test_timeline(self):
        r=reconstruct(fixture(),HOME); self.assertEqual([a['new_stars'] for a in r['timeline']],[2,2,1]); self.assertEqual(r['timeline'][-1]['score_before'],[2,2]); self.assertEqual(r['timeline'][-1]['score_after'],[3,2]); self.assertEqual(r['opponent']['unused_attack_slots'],1); self.assertEqual(len(r['players'][0]['defense']),1)
    def test_invalid(self):
        for key,value in [('attacksPerMember',1),('state','inWar')]:
            w=fixture(); w[key]=value
            with self.assertRaises(ValueError): reconstruct(w,HOME)
    def test_duplicate(self):
        w=fixture(); w['clan']['members'][0]['attacks'][1]['order']=1
        with self.assertRaises(ValueError): reconstruct(w,HOME)
    def test_score(self):
        w=fixture(); w['clan']['stars']=4
        with self.assertRaises(ValueError): reconstruct(w,HOME)
    def test_db(self):
        db=sqlite3.connect(':memory:'); db.executescript('CREATE TABLE wars(war_id,raw_json,updated_at,state,end_time); CREATE TABLE war_attacks(war_id,attack_order,attacker_tag,defender_tag,attacker_clan,stars,destruction,duration,first_observed,last_observed);'); wid='Regular:'+HOME+':20261202T000000.000Z'; db.execute('INSERT INTO wars VALUES(?,?,?,?,?)',(wid,json.dumps(fixture()),'2026-12-02T00:01:00+00:00','warEnded','20261202T000000.000Z')); db.commit(); self.assertEqual(read_history(db)['wars'][0]['status'],'validated_final'); self.assertEqual(db.execute('PRAGMA query_only').fetchone()[0],1)
if __name__=='__main__': unittest.main()
