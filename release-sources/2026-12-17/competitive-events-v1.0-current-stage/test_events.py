import unittest
from events import detect,discover

def fixture():
    def row(order,before,after,stars):
        return dict(order=order,attacker_clan='#AAA',attacker_tag='#P'+str(order)+'X',attacker_name=str(order),defender_tag='#DDD',stars=stars,new_stars=after-before,score_before=[before,0],score_after=[after,0])
    return dict(status='validated_final',clan_tag='#AAA',opponent_tag='#BBB',start_time='2026-12-15T00:00:00+00:00',end_time='2026-12-16T00:00:00+00:00',sources=['fixture'],analysis=dict(own=dict(attack_allowance=2,score=3),timeline=[row(1,0,3,3),row(2,3,3,3)]))
class Tests(unittest.TestCase):
    def test_completion(self):
        a,b=detect(fixture());self.assertEqual(a['attack_order'],1);self.assertEqual(b['attack_order'],2);self.assertFalse(a['delivery_eligible']);self.assertIsNone(a['actual_event_time'])
    def test_nonperfect(self):
        w=fixture();w['analysis']['own']['score']=2;self.assertEqual(detect(w),[])
    def test_live(self):
        w=fixture();w['status']='observed_not_validated';self.assertEqual(detect(w),[])
    def test_identity(self):
        w=fixture();a=detect(w);w['end_time']='revised';self.assertEqual(a[0]['event_id'],detect(w)[0]['event_id'])
    def test_dedup(self):
        w=fixture();self.assertEqual(len(discover(dict(wars=[w,w],coverage='partial',warnings=[]))['events']),2)
    def test_conflict(self):
        w=fixture();v=fixture();v['analysis']['timeline'][0]['attacker_tag']='#XXX';r=discover(dict(wars=[w,v],coverage='partial',warnings=[]));self.assertEqual(len(r['conflicting_event_ids']),1);self.assertEqual(len(r['events']),1)
if __name__=='__main__':unittest.main()
