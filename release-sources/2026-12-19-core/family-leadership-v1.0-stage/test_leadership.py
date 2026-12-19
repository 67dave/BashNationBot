import json, sqlite3, tempfile, unittest
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch
import family_leadership as f

CLAN=f.FAMILY[1]; OTHER=f.FAMILY[2]; A='#AAA'; B='#BBB'; C='#CCC'
NOW=datetime.fromisoformat('2026-12-19T12:00:00-05:00')
T1='2026-12-18T12:00:00+00:00';T2='2026-12-18T16:00:00+00:00';T3='2026-12-19T12:00:00+00:00'
def person(t,don=None):
    x={'tag':t,'name':t}
    if don is not None:x['donations']=don
    return x
def profile(t,clan,**fields):return {'tag':t,'clan':{'tag':clan},**fields}

class FamilyActivity(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.path=self.root/'family.db'
        self.db=sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.executescript('''
          CREATE TABLE roster_history(clan_tag,observed_at,raw_json);
          CREATE TABLE player_history(player_tag,clan_tag,observed_at,raw_json);
          CREATE TABLE upgrades(player_tag,clan_tag,category,village,item,old_level,new_level,previous_observation,detected_at);
        ''')
    def roster(self,ts,people,clan=CLAN):
        self.db.execute('INSERT INTO roster_history VALUES(?,?,?)',(clan,ts,json.dumps(people)))
    def profile(self,t,ts,p,clan=CLAN):
        self.db.execute('INSERT INTO player_history VALUES(?,?,?,?)',(t,clan,ts,json.dumps(p)))
    def upgrade(self,t,old,new,clan=CLAN):
        self.db.execute('INSERT INTO upgrades VALUES(?,?,?,?,?,?,?,?,?)',(t,clan,'hero','home','Example',old,new,T1,T2))
    def standard(self):
        self.roster(T1,[person(A,10),person(B)])
        self.roster(T2,[person(A,15),person(B)])
        self.roster(T3,[person(A,1),person(B)])
        self.profile(A,T1,profile(A,CLAN,attackWins=2,expLevel=10))
        self.profile(A,T2,profile(A,CLAN,attackWins=4,expLevel=11))
        self.profile(A,T3,profile(A,CLAN,attackWins=7,expLevel=11))
    def run_projection(self,selected=(A,B),ts=T3):
        self.db.commit(); before=self.path.read_bytes()
        with f.read_only(self.path,99999999999) as db:
            data,meta=f.family_activity(db,CLAN,'2026-12',selected,f.date_stamp(ts),NOW)
        self.assertEqual(before,self.path.read_bytes())
        return data,meta
    def test_positive_reset_cross_day_unknown(self):
        self.standard(); r,m=self.run_projection()
        x=r[A]['windows']['month']
        self.assertEqual(x['observed_positive_amounts']['donated'],5)
        self.assertEqual(x['observed_positive_amounts']['attack_wins'],5)
        self.assertEqual(x['confirmed_counter_change_days_lower_bound'],1)
        self.assertEqual(x['uncertain_gameplay_intervals']['attack_wins'],1)
        self.assertEqual(r[A]['reset_intervals_excluded']['donated'],1)
        self.assertIsNone(r[B]['windows']['month']['observed_positive_amounts']['donated'])
        self.assertIsNone(r[B]['windows']['month']['confirmed_counter_change_days_lower_bound'])
        self.assertIsNone(r[A]['active_days'])
        self.assertIsNone(r[A]['giveaway_eligibility'])
    def test_cross_clan_not_used(self):
        self.standard()
        self.profile(A,T2,profile(A,OTHER,attackWins=999),OTHER)
        self.roster(T2,[person(C,999)],OTHER)
        self.upgrade(A,1,99,OTHER)
        r,m=self.run_projection()
        self.assertEqual(r[A]['windows']['month']['observed_positive_amounts']['attack_wins'],5)
        self.assertIsNone(r[A]['windows']['month']['observed_positive_amounts']['upgrade'])
        self.assertEqual(set(r),{A,B})
    def test_profile_moved_clan_breaks_comparison(self):
        self.roster(T1,[person(A),person(B)]);self.roster(T3,[person(A),person(B)])
        self.profile(A,T1,profile(A,CLAN,attackWins=2))
        self.profile(A,T2,profile(A,OTHER,attackWins=90))
        self.profile(A,T3,profile(A,CLAN,attackWins=92))
        r,m=self.run_projection()
        self.assertEqual(m['profile_scope_rejected'],1)
        self.assertIsNone(r[A]['windows']['month']['observed_positive_amounts']['attack_wins'])
    def test_roster_absence_breaks_profile_compare(self):
        self.roster(T1,[person(A),person(B)]);self.roster(T2,[person(B)]);self.roster(T3,[person(A),person(B)])
        self.profile(A,T1,profile(A,CLAN,attackWins=2));self.profile(A,T3,profile(A,CLAN,attackWins=8))
        r,_=self.run_projection()
        self.assertIsNone(r[A]['windows']['month']['observed_positive_amounts']['attack_wins'])
    def test_zero_is_observed_only(self):
        self.roster(T1,[person(A,0),person(B)]);self.roster(T3,[person(A,0),person(B)])
        r,_=self.run_projection()
        self.assertEqual(r[A]['windows']['month']['observed_positive_amounts']['donated'],0)
        self.assertIsNone(r[B]['windows']['month']['observed_positive_amounts']['donated'])
        self.assertEqual(r[A]['windows']['month']['confirmed_counter_change_days_lower_bound'],0)
    def test_upgrade_dedup_and_conflict(self):
        self.standard(); self.upgrade(A,1,2);self.upgrade(A,1,2)
        r,m=self.run_projection();self.assertEqual(r[A]['windows']['month']['observed_positive_amounts']['upgrade'],1)
        self.upgrade(A,1,3)
        r,m=self.run_projection();self.assertIsNone(r[A]['windows']['month']['observed_positive_amounts']['upgrade'])
        self.assertEqual(m['conflicting_upgrade_keys_withheld'],1)
    def test_duplicate_snapshot_stops(self):
        self.standard();self.roster(T3,[person(A),person(B)])
        with self.assertRaises(ValueError):self.run_projection()
    def test_latest_roster_mismatch_stops(self):
        self.standard()
        with self.assertRaises(ValueError):self.run_projection((A,))
    def test_wrong_profile_identity_stops(self):
        self.standard();self.profile(A,'2026-12-19T13:00:00+00:00',profile(C,CLAN,attackWins=999))
        with self.assertRaises(ValueError):self.run_projection()
    def test_future_roster_stops(self):
        self.standard();self.roster('2026-12-20T13:00:00+00:00',[person(A),person(B)])
        with self.assertRaises(ValueError):self.run_projection()

class WarAndOutput(unittest.TestCase):
    def war(self,kind='CWL',clan=CLAN):
        row=dict(player_tag=A,lineup_appearances=1,attack_opportunities=1,attacks_used=0,missed_attacks=1,
                 rounds=[{'round':1,'missed_attacks':1,'war_id':'#WAR','observed_at':T2}],wars=[])
        return dict(schema_version=1,war_type=kind,clan_tag=clan,season='2026-12',
                    validated_finalized_wars=1,coverage='PARTIAL',players=[row])
    def test_cwl_missing_player_null(self):
        m,meta=f.summarize_war(self.war(),CLAN,'2026-12','CWL',{A,B})
        self.assertIsNone(m.get(B))
        self.assertEqual(m[A]['missed_attacks'],1)
        self.assertEqual(m[A]['last_missed_archived_lineup']['round'],1)
    def test_regular_period_and_last_miss(self):
        p=self.war('REGULAR');p['players'][0]['wars']=[{'end_time':T1,'missed_attacks':1,'observed_at':T2},{'end_time':T2,'missed_attacks':1,'observed_at':T3}]
        m,meta=f.summarize_war(p,CLAN,'2026-12','REGULAR',{A})
        self.assertEqual(m[A]['last_missed_archived_lineup']['end_time'],T2)
        self.assertEqual(meta['period_basis'],'UTC_WAR_END_MONTH')
    def test_wrong_scope_rejected(self):
        with self.assertRaises(ValueError):f.summarize_war(self.war(clan=OTHER),CLAN,'2026-12','CWL',{A})
        with self.assertRaises(ValueError):f.project(Path('/not-used'),'#UNKNOWN','2026-12',NOW)
    def test_duplicate_war_member_rejected(self):
        x=self.war();x['players']*=2
        with self.assertRaises(ValueError):f.summarize_war(x,CLAN,'2026-12','CWL',{A})
    def test_coverage_arithmetic_rejected(self):
        p=self.war();p['players'][0]['attacks_used']=2
        with self.assertRaises(ValueError):f.summarize_war(p,CLAN,'2026-12','CWL',{A})
    def test_scope_join_names_ignored(self):
        ro=dict(roster_status='RECENT_OBSERVATION',roster_observed_at=T3,roster_members=[dict(player_tag=A,observed_name='Same'),dict(player_tag=B,observed_name='Same')])
        with tempfile.TemporaryDirectory() as s:
            root=Path(s);(root/'family').mkdir()
            with sqlite3.connect(root/'family/players.db'):pass
            with patch.object(f.directory,'roster',return_value=ro),patch.object(f,'family_activity',return_value=({A:{},B:{}},{})),patch.object(f.directory,'historical',side_effect=lambda db,cl,k,mo,**kw:self.war(k)):
                out=f.project(root,CLAN,'2026-12',NOW)
            self.assertEqual(len(out['players']),2)
            self.assertIsNone(out['players'][1]['war_participation']['CWL'])
            self.assertIsNone(out['players'][1]['giveaway_eligibility'])
            self.assertEqual(out['visibility'],'PRIVATE_BACKEND')
    def test_response_bound(self):
        with patch.object(f,'MAX_OUTPUT',10):
            with self.assertRaises(ValueError):f.encode({'x':'1234567890'})
    def test_future_month(self):
        with self.assertRaises(ValueError):f.project(Path('/not-used'),CLAN,'2027-01',NOW)
