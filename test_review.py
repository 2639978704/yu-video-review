import unittest, tempfile
from pathlib import Path
from review import union, cues, ranges, gaps, conflicts, group_ocr, media_ok
class Test(unittest.TestCase):
 def test_intervals(self):
  self.assertEqual(union([(0,4),(3,6),(6,7),(9,10)]),[(0,7),(9,10)])
  self.assertEqual(gaps([(1,3),(2,4)],5),[(0,1),(4,5)])
  self.assertEqual(ranges(720),[(i,i+120) for i in range(0,720,120)]);self.assertEqual(ranges(121)[-1],(120,121))
 def test_subs(self):
  t='WEBVTT\n\n00:01.000 --> 00:04.000 align:start\n甲 20\n\n00:00:03,000 --> 00:00:09,000\n乙\n\n00:04.000 --> 00:04.500\n\n'
  self.assertEqual(cues(t,5),[(1,4,'甲 20'),(3,5,'乙')]);self.assertTrue(conflicts([(1,4,'甲 20')],[(2,5,'甲 21')]))
  self.assertFalse(conflicts([(1,4,'20')],[(5,6,'21')]))
 def test_sparse(self):
  x=group_ocr([(0,'甲',.97),(2,'甲',.96),(8,'甲',.96),(9,'乙',.35)])
  self.assertEqual(len(x),3);self.assertEqual(x[0][:2],(0,2));self.assertEqual(x[1][:2],(8,8));self.assertFalse(x[2][-1])
