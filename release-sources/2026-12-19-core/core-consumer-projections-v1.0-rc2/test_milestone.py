import tempfile,unittest
from pathlib import Path
import record_milestone as m
class DocTests(unittest.TestCase):
    def test_backups_and_idempotence(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);docs=root/'docs';docs.mkdir()
            for n in m.NAMES:(docs/n).write_bytes(b'# Existing heading\n\nPrior evidence\n')
            backup=m.commit(docs,root)
            self.assertIsNotNone(backup)
            for n in m.NAMES:
                self.assertEqual((backup/n).read_bytes(),b'# Existing heading\n\nPrior evidence\n')
                self.assertIn(m.BLOCK,(docs/n).read_bytes())
            self.assertIsNone(m.commit(docs,root))
if __name__=='__main__':unittest.main()
