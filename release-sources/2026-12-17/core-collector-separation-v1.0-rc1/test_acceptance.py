import unittest
import acceptance

class Acceptance(unittest.TestCase):
    def test_fresh(self):
        self.assertEqual(acceptance.check(
            {k:{"id":1,"success":1} for k in acceptance.REQUIRED},
            {k:{"id":2,"success":1} for k in acceptance.REQUIRED}),[])
    def test_old(self):
        rows={k:{"id":1,"success":1} for k in acceptance.REQUIRED}
        self.assertEqual(acceptance.check(rows,rows),list(acceptance.REQUIRED))
    def test_failed(self):
        old={k:{"id":1,"success":1} for k in acceptance.REQUIRED}
        new={k:{"id":2,"success":1} for k in acceptance.REQUIRED}
        new["Players"]["success"]=0
        self.assertEqual(acceptance.check(old,new),["Players"])
    def test_cwl_out_of_season(self):
        new={k:{"id":1,"success":1} for k in acceptance.REQUIRED}
        new["CWL"]={"id":2,"success":0}
        self.assertEqual(acceptance.check({},new),[])
if __name__=="__main__":
    unittest.main()
