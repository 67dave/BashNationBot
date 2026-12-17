import unittest, sqlite3, json, copy
from player_war_intelligence import project,normalize_war,HOME
A='#AAA'; B='#BBB'; C='#CCC'; D='#DDD'; E='#EEE'; W='#WWW'; O='#OOO'; SEASON='2026-12'; OBS='2026-12-10T00:00:00+00:00'
def war(attacks=True):
    a=dict(tag=A,name='Blaze',townhallLevel=17)
    b=dict(tag=B,name='Blaze',townhallLevel=18)
    if attacks: a['attacks']=[dict(order=1,attackerTag=A,defenderTag=C,stars=3,destructionPercentage=100,duration=97)]
    return dict(state='warEnded',teamSize=2,attacksPerMember=1,startTime='20261208T000000.000Z',endTime='20261209T000000.000Z',clan=dict(tag=HOME,name='Home',members=[a,b],attacks=int(attacks),stars=3 if attacks else 0,destructionPercentage=50 if attacks else 0),opponent=dict(tag=O,name='Opponent',members=[dict(tag=C,name='Opponent 1',townhallLevel=19),dict(tag=D,name='Opponent 2',townhallLevel=18)],attacks=0,stars=0,destructionPercentage=0))
class Tests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:'); self.db.executescript('''CREATE TABLE family_groups(group_id,season,observed_at,raw_json); CREATE TABLE family_wars(war_tag,group_id,season,round_number,observed_at,raw_json); CREATE TABLE cwl_seasons(season_id,season,clan_tag); CREATE TABLE cwl_wars(war_tag,season_id,round_number,observed_at,raw_json); CREATE TABLE cwl_attacks(war_tag,attack_order,attacker_tag,defender_tag,attacker_clan,stars,destruction,duration);'''); self.g=dict(season=SEASON,state='ended',clans=[dict(tag=HOME),dict(tag=O)],rounds=[dict(warTags=[W])]); self.w=war()
    def query(self,**kw):
        self.db.execute('INSERT INTO family_groups VALUES (?,?,?,?)',('g',SEASON,OBS,json.dumps(self.g))); self.db.execute('INSERT INTO family_wars VALUES (?,?,?,?,?,?)',(W,'g',SEASON,1,OBS,json.dumps(self.w))); self.db.commit(); return project(self.db,SEASON,**kw)
    def tearDown(self): self.db.close()
    def test_perfect_and_missed(self):
        r=self.query(); self.assertEqual(r['coverage'],'COMPLETE'); a,b=r['players']; self.assertTrue(a['perfect_full_season']); self.assertEqual(a['attack_stars'],3); self.assertEqual(b['missed_attacks'],1); self.assertFalse(b['perfect_full_season']); self.assertEqual(a['rounds'][0]['attacks'][0]['defender_th'],19)
    def test_duplicate_name(self): self.assertEqual(self.query(name='blaze')['match_status'],'AMBIGUOUS')
    def test_tag_selection(self): self.assertEqual(len(self.query(player=A)['players']),1)
    def test_unknown(self): self.assertEqual(self.query(player=E)['match_status'],'NOT_FOUND_IN_VALIDATED_WARS')
    def test_wrong_clan(self):
        with self.assertRaises(ValueError): self.query(clan=O)
    def test_live(self):
        self.w['state']='inWar'; r=self.query(); self.assertEqual(r['validated_finalized_wars'],0); self.assertEqual(r['players'],[])
    def test_partial_schedule(self):
        self.g['rounds'].append(dict(warTags=['#0'])); r=self.query(); self.assertEqual(r['coverage'],'PARTIAL'); self.assertIsNone(r['players'][0]['perfect_full_season']); self.assertEqual(r['players'][0]['rounds'][1]['lineup_state'],'unknown')
    def test_missing_lineup(self): self.w['clan']['members'].pop(); self.assertEqual(self.query()['validated_finalized_wars'],0)
    def test_score_mismatch(self): self.w['clan']['stars']=2; self.assertEqual(self.query()['validated_finalized_wars'],0)
    def test_duplicate_order(self): self.w['clan']['members'][1]['attacks']=[dict(order=1,attackerTag=B,defenderTag=D,stars=3,destructionPercentage=100)]; self.assertEqual(self.query()['validated_finalized_wars'],0)
    def test_dedicated_conflict(self): self.db.execute('INSERT INTO cwl_attacks VALUES (?,?,?,?,?,?,?,?)',(W,1,A,C,HOME,2,100,97)); self.assertEqual(self.query()['validated_finalized_wars'],0)
    def test_duplicate_archive(self):
        self.db.execute('INSERT INTO cwl_seasons VALUES (?,?,?)',('s',SEASON,HOME)); self.db.execute('INSERT INTO cwl_wars VALUES (?,?,?,?,?)',(W,'s',1,OBS,json.dumps(self.w))); self.assertEqual(self.query()['players'][0]['attack_stars'],3)
    def test_conflicting_archive(self):
        self.db.execute('INSERT INTO cwl_seasons VALUES (?,?,?)',('s',SEASON,HOME)); self.db.execute('INSERT INTO cwl_wars VALUES (?,?,?,?,?)',(W,'s',1,OBS,json.dumps(war(False)))); self.assertEqual(self.query()['validated_finalized_wars'],0)
    def test_not_roster_dependent(self): self.assertEqual(self.query(player=A)['players'][0]['player_tag'],A)
    def test_regular_validator(self):
        w=war(); w['attacksPerMember']=2; self.assertEqual(len(normalize_war(w,2)[2]),1)
    def test_unfinalized_group(self): self.g['state']='inWar'; self.assertIsNone(self.query()['players'][0]['perfect_full_season'])
    def test_missing_schedule(self): self.assertEqual(project(self.db,SEASON)['coverage'],'UNAVAILABLE')
if __name__=='__main__': unittest.main()
