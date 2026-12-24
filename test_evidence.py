import unittest, tempfile, os, json
from unittest.mock import patch
from pathlib import Path
import review as rv
class Evidence(unittest.TestCase):
 def test_pcm(self):
  import numpy as np
  from types import SimpleNamespace
  fake=SimpleNamespace(transcribe=lambda x,**kw:([SimpleNamespace(start=0.25,end=2.5,text='演练')],None) if isinstance(x,np.ndarray) and x.dtype==np.float32 and x.shape==(32000,) and kw.get('vad_filter') else ([],None))
  with patch.object(rv,'_asr',fake),patch.object(rv,'cmd',return_value=SimpleNamespace(stdout=bytes(128000))) as fn,patch.object(Path,'is_file',return_value=True):
   st,words=rv.voice(Path('demo.mp4'),{'audio':True},120,122,None,None,True)
   self.assertIn('f32le',fn.call_args[0][0]);self.assertEqual(words,[(120.25,122,'演练')]);self.assertIn('ASR',st)
 def test_skips(self):
  with patch.object(rv,'cmd',side_effect=AssertionError):
   self.assertEqual(rv.voice(None,{'audio':False},0,10,None,None,True),('无音轨',[]))
   self.assertIn('未转写',rv.voice(None,{'audio':True},0,10,None,'.srt',True)[0])
 def test_subtitle_source(self):
  with tempfile.TemporaryDirectory(dir=rv.ROOT) as d:
   p=Path(d)/'test.mp4';p.with_suffix('.vtt').write_text('WEBVTT\n\n00:01.000 --> 00:04.000\n甲\n\n00:03.000 --> 00:08.000\n乙\n',encoding='utf8');source,items,bad=rv.subtitles(p,{'duration':5});self.assertEqual((source,bad),('.vtt',[]));self.assertEqual(rv.union((s,e) for s,e,_ in items),[(1,5)])
 def test_integrity(self):
  with tempfile.TemporaryDirectory(dir=rv.ROOT) as d:
   seg=Path(d);p=seg/'full';q=seg/'band';p.write_bytes(b'1');q.write_bytes(b'2');a=dict(start=0,end=120,valid=1,frames=[dict(full='full',band='band',sha=[rv.digest(p),rv.digest(q)])]);rv.dump(seg/'done.json',dict(tag='t',data=a,checksum=rv.fingerprint(a)));self.assertTrue(rv.cached(seg,'t',0,120));q.write_bytes(b'bad');self.assertIsNone(rv.cached(seg,'t',0,120))
if __name__=='__main__':unittest.main()
