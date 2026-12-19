import unittest,tempfile,sqlite3
from pathlib import Path
from family_coverage import coverage,FAMILY

class Coverage(unittest.TestCase):
    def test_separate_scope_and_unknown(self):
        with tempfile.TemporaryDirectory() as s:
            root=Path(s)
            with sqlite3.connect(root/'clan.db') as db:
                db.execute('CREATE TABLE clan_roster_history(clan_tag,observed_at)')
                db.execute('INSERT INTO clan_roster_history VALUES(?,?)',(FAMILY[1],'2026-12-18'))
            before=(root/'clan.db').read_bytes()
            result=coverage(root)
            self.assertEqual(result[FAMILY[1]]['clan.db:clan_roster_history']['rows'],1)
            self.assertEqual(result[FAMILY[0]]['clan.db:clan_roster_history']['rows'],0)
            self.assertIsNone(result[FAMILY[1]]['family/players.db:player_history']['rows'])
            self.assertEqual((root/'clan.db').read_bytes(),before)
            self.assertFalse((root/'family/players.db').exists())
