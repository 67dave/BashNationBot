import unittest
import tempfile
import sqlite3
import json
from pathlib import Path
from dataclasses import asdict
from cwl_league_rules import get_rules, UnverifiedRules
from season_readiness import january_preview, final_result, display, report

TAG = "#TEST"

def group(size=8, rank=1, league="Champion I"):
    r = size - 1
    rows = [{"tag": TAG if i == rank else "#T"+str(i), "rank": i, "completed_wars": r}
            for i in range(1, size+1)]
    return dict(season="2026-12", valid=True, total_rounds=r, through_round=r,
                latest_complete_round=r, rounds_excluded=[], expected_wars=r*size//2,
                finalized_wars=r*size//2, standings=rows)

def info(size=8, league="Champion I"):
    return dict(status="VERIFIED", season="2026-12", clan_tag=TAG, group_size=size,
                league=league, rules=asdict(get_rules("2026-12", league, size)))

class TestRules(unittest.TestCase):
    def test_ladder(self):
        for previous, target in zip(["Champion I","Titan III","Titan II","Titan I"],
                                    ["Titan III","Titan II","Titan I","Legend"]):
            r = january_preview(previous,8)
            self.assertEqual(r["rules"]["promotion_target"],target)
            self.assertEqual((r["rules"]["promotion_slots"],r["rules"]["relegation_slots"]),(1,2))
            self.assertEqual(r["status"],"PROPOSED_NOT_VERIFIED")
    def test_legend(self):
        r=january_preview("Legend League",8)
        self.assertEqual(r["rules"]["promotion_slots"],0)
        self.assertEqual(r["suggested_primary_objective"],"GROUP_FIRST")
        self.assertIsNone(r["rules"]["promotion_target"])
    def test_short_group(self):
        for league in ("Champion I","Titan III","Titan II","Titan I","Legend","Master III"):
            r=january_preview(league,6)
            self.assertEqual(r["rules"]["relegation_slots"],0)
            self.assertIsNone(r["rules"]["relegation_target"])
    def test_no_january_live(self):
        with self.assertRaises(UnverifiedRules):
            get_rules("2027-01","Champion I",8)
    def test_december_unchanged(self):
        r=get_rules("2026-12","Champion I",6)
        self.assertEqual((r.relegation_slots,r.promotion_slots),(0,1))
    def test_invalid_size(self):
        for n in (True, 7, 4, 9, 8.0):
            with self.assertRaises(ValueError):
                january_preview("Champion I",n)
    def test_display(self):
        self.assertEqual(display("Titan III"),"Titan League III")
        self.assertEqual(display("Legend"),"Legend League")

class TestFinal(unittest.TestCase):
    def test_promoted(self):
        r=final_result(group(),TAG,info())
        self.assertEqual((r["final_rank"],r["outcome"],r["next_league"]),(1,"PROMOTED","Titan III"))
        self.assertFalse(r["next_league_observed"])
    def test_stayed(self):
        r=final_result(group(8,2),TAG,info())
        self.assertEqual((r["outcome"],r["next_league"]),("STAYED","Champion I"))
    def test_relegated(self):
        r=final_result(group(8,8),TAG,info())
        self.assertEqual((r["outcome"],r["next_league"]),("RELEGATED","Champion II"))
    def test_short_group_stayed(self):
        r=final_result(group(6,6),TAG,info(6))
        self.assertEqual(r["outcome"],"STAYED")
    def test_finalization(self):
        g=group(); g["finalized_wars"]-=1
        self.assertIsNone(final_result(g,TAG,info())["final_rank"])
    def test_missing(self):
        self.assertEqual(final_result(None,TAG,{})["outcome"],"UNKNOWN")
    def test_tie(self):
        g=group(); g["standings"][1]["rank"]=1
        self.assertIsNone(final_result(g,TAG,info())["final_rank"])
    def test_unknown_rules(self):
        r=final_result(group(),TAG,{})
        self.assertEqual((r["final_rank"],r["outcome"],r["next_league"]),(1,"UNKNOWN",None))
    def test_wrong_season(self):
        i=info(); i["season"]="2027-01"
        self.assertEqual(final_result(group(),TAG,i)["outcome"],"UNKNOWN")
    def test_rule_mismatch(self):
        i=info(); i["rules"]["promotion_slots"]=2
        self.assertEqual(final_result(group(),TAG,i)["outcome"],"UNKNOWN")

class TestReadOnlyFixture(unittest.TestCase):
    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); (root/"data/cwl_rules").mkdir(parents=True)
            tag="#YOURCLANTAG"
            tags=[tag]+["#FAKE"+str(n) for n in range(1,6)]
            reg=root/"data/cwl_rules/league_history.db"
            with sqlite3.connect(reg) as db:
                db.executescript("""
                    CREATE TABLE schema_migrations(version INTEGER);
                    INSERT INTO schema_migrations VALUES(1);
                    CREATE TABLE season_assignments(season,clan_tag,league,status);
                    CREATE TABLE assignment_evidence(season,clan_tag,source);
                    """)
                db.execute("INSERT INTO season_assignments VALUES(?,?,?,?)",("2026-12",tag,"Champion I","VERIFIED"))
                db.execute("INSERT INTO season_assignments VALUES(?,?,?,?)",("2027-01",tag,"Titan III","PROVISIONAL"))
                db.execute("INSERT INTO assignment_evidence VALUES(?,?,?)",("2026-12",tag,"fixture"))
            source=root/"data/clan.db"
            with sqlite3.connect(source) as db:
                db.executescript("""
                    CREATE TABLE family_groups(group_id,season,observed_at,raw_json);
                    CREATE TABLE family_wars(war_tag,group_id,season,observed_at,raw_json);
                    """)
                rotating=tags[:]; rounds=[]
                for n in range(5):
                    war_tags=[]
                    for m in range(3):
                        a,b=rotating[m],rotating[-1-m]
                        if tag==b: a,b=b,a
                        wt=f"#W{n}{m}"; war_tags.append(wt)
                        war={"state":"warEnded","clan":{"tag":a,"stars":45,"destructionPercentage":100},
                             "opponent":{"tag":b,"stars":10,"destructionPercentage":40}}
                        db.execute("INSERT INTO family_wars VALUES(?,?,?,?,?)",(wt,"g","2026-12","2026-12-15",json.dumps(war)))
                    rounds.append({"warTags":war_tags})
                    rotating=[rotating[0],rotating[-1],*rotating[1:-1]]
                raw={"clans":[{"tag":t,"name":t} for t in tags],"rounds":rounds}
                db.execute("INSERT INTO family_groups VALUES(?,?,?,?)",("g","2026-12","2026-12-15",json.dumps(raw)))
            before={p:p.read_bytes() for p in (reg,source)}
            data=report(root)
            home=data["clans"][0]
            self.assertEqual(home["december_final"]["outcome"],"PROMOTED")
            self.assertEqual(home["december_final"]["next_league"],"Titan III")
            self.assertFalse(home["january_assignment_registry_verified"])
            self.assertEqual(home["january_race_status"],"UNVERIFIED")
            self.assertEqual(len(home["january_rule_preview"]),2)
            for p,blob in before.items(): self.assertEqual(p.read_bytes(),blob)

if __name__=="__main__": unittest.main()
