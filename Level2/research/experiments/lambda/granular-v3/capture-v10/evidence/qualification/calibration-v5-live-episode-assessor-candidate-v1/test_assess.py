import importlib.util,tempfile,unittest,json
from pathlib import Path
p=Path(__file__).with_name('assess.py');s=importlib.util.spec_from_file_location('episode',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Tests(unittest.TestCase):
 def test_live_refused_before_any_ledger_or_output_read(self):
  with tempfile.TemporaryDirectory()as d:
   with self.assertRaisesRegex(ValueError,'STILL_LIVE'):m.assess(Path(d),'a'*32,'b'*32)
   self.assertEqual(list(Path(d).iterdir()),[])
 def test_terminal_without_cleanup_refused(self):
  with tempfile.TemporaryDirectory()as d:
   r=Path(d);t=r/m.TX;t.mkdir(parents=True);(t/'terminal.json').write_text(json.dumps({'status':'COMPLETED','error':None,'ack_removed':False,'stop_request_unchanged':True}))
   with self.assertRaisesRegex(ValueError,'NOT_SETTLED'):m.assess(r,'a'*32,'b'*32)
 def test_protected_and_symlink_refused(self):
  with tempfile.TemporaryDirectory()as d:
   r=Path(d)
   for name in ('../escape','evidence/raw/reserve.jsonl','confirmation.json'):
    with self.assertRaises(ValueError):m.safe(r,name)
   (r/'alias').symlink_to(r/'missing')
   with self.assertRaisesRegex(ValueError,'SYMLINK'):m.safe(r,'alias')
if __name__=='__main__':unittest.main()
