import unittest
from copy import deepcopy
from audit import *
A,B=list(CLANS)[:2]
def hit(stars=3,net=3,ath=15,dth=16,duration=70):
    return dict(stars=stars,new_stars=net,attacker_th=ath,defender_th=dth,duration=duration)
def row(kind,off,defense=(),id='one'):
    d=dict(opportunities=1 if kind=='CWL' else 2,attacks_used=len(off),missed_attacks=(1 if kind=='CWL' else 2)-len(off),opponent_tag='#OPP',opponent_name='Opponent',observed_at='2026-12-19T01:00:00+00:00')
    if kind=='CWL':d.update(war_id=id,round=1,lineup_state='present',attacks=list(off),defenses=list(defense))
    else:d.update(start_time='2026-12-15T00:00:00+00:00',end_time='2026-12-16T00:00:00+00:00',offense=list(off),defense=list(defense))
    return d
def source(clan,kind,players):
    return dict(clan_tag=clan,war_type=kind,coverage='PARTIAL',validated_finalized_wars=1,warnings=[],players=[dict(player_tag=t,observed_names=[t],lineup_appearances=len(rs),**{'rounds' if kind=='CWL' else 'wars':rs}) for t,rs in players])
class AuditTests(unittest.TestCase):
    def test_combined(self):
        result=run([source(A,'CWL',[('one',[row('CWL',[hit()])])]),source(A,'REGULAR',[('one',[row('REGULAR',[hit(),hit(net=0)])])])],'2026-12')
        p=result['players'][0]['combined']
        self.assertEqual((p['lineups'],p['attacks'],p['triples'],p['net_stars'],p['raw_stars'],p['regular_double_triples']),(2,3,3,6,9,1))
        self.assertEqual(result['clan_summary'][CLANS[A]]['perfect_wars'],2)
    def test_selected_not_played(self):
        p=count_lineup('REGULAR',row('REGULAR',[]))
        self.assertEqual((p['lineups'],p['wars_attacked'],p['missed']),(1,0,2))
    def test_cleanup(self):
        p=count_lineup('REGULAR',row('REGULAR',[hit(net=1),hit(net=0)]))
        self.assertEqual((p['cleanup_triples'],p['cleanup_stars'],p['fresh_triples'],p['zero_net_attacks']),(1,1,0,1))
    def test_hold(self):
        p=count_lineup('REGULAR',row('REGULAR',[],[hit(2,2),hit(1,0)]))
        self.assertEqual((p['held_bases'],p['multiple_attack_holds']),(1,1))
        self.assertEqual(count_lineup('REGULAR',row('REGULAR',[]))['held_bases'],0)
        self.assertEqual(count_lineup('CWL',row('CWL',[],[hit()]))['held_bases'],0)
    def test_cwl_absent(self):
        s=source(A,'CWL',[('one',[row('CWL',[hit()])])])
        s['players'][0]['rounds'].append({'round':2,'lineup_state':'absent'})
        self.assertEqual(player_rows([s])[0]['combined']['lineups'],1)
    def test_family_change(self):
        p=player_rows([source(A,'CWL',[('one',[row('CWL',[hit()])])]),source(B,'REGULAR',[('one',[row('REGULAR',[hit()])])])])[0]
        self.assertEqual(len(p['clans']),2); self.assertEqual(p['combined']['lineups'],2)
    def test_duplicate(self):
        a=source(A,'CWL',[('one',[row('CWL',[hit()])])])
        b=source(B,'CWL',[('one',[row('CWL',[hit()])])])
        with self.assertRaises(ValueError):player_rows([a,b])
    def test_duplicate_scope(self):
        a=source(A,'CWL',[('one',[row('CWL',[hit()])])])
        with self.assertRaises(ValueError):player_rows([a,a])
    def test_missing_th_duration(self):
        p=count_lineup('CWL',row('CWL',[hit(ath=None,dth=None,duration=None)]))
        self.assertEqual(p['higher_th_triples'],0);self.assertIsNone(p['fastest_triple_seconds'])
    def test_minimum_sample(self):
        a=source(A,'CWL',[('one',[row('CWL',[hit()])])])
        self.assertNotIn('highest_triple_rate_min_5_attacks',rankings(player_rows([a])))
    def test_ties(self):
        a=source(A,'CWL',[('one',[row('CWL',[hit()])]),('two',[row('CWL',[hit()])])])
        top=rankings(player_rows([a]))['most_wars_selected'][0]
        self.assertEqual(len(top['players']),2)
    def test_actual_war_coverage(self):
        a=source(A,'CWL',[('one',[row('CWL',[hit()])])])
        a['validated_finalized_wars']=2
        with self.assertRaises(ValueError):run([a],'2026-12')
    def test_net_score_not_raw(self):
        a=source(A,'REGULAR',[('one',[row('REGULAR',[hit(net=2),hit(net=0)])])])
        self.assertFalse(run([a],'2026-12')['war_details'][0]['perfect_score'])
    def test_invalid_allowance(self):
        r=row('CWL',[hit(),hit()])
        with self.assertRaises(ValueError):count_lineup('CWL',r)
if __name__=='__main__':unittest.main()
