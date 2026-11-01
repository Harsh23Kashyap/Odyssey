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
class Carry(unittest.TestCase):
 def fixture(self):
  raw=b'fixed historical prefix\n';rows=[{'record_type':kind,'attempt_id':str(n),'cell_id':'cell','cohort':'retained'if n>=2 else'conditioning','qualification':{'benchmark_eligible':True}}for n in range(5)for kind in ('DISPATCH','OUTCOME')]
  original={'prefix_ref':{'bytes':len(raw),'sha256':m.sha(raw)},'proof_refs':[],'charged_attempt_ids':[str(n)for n in range(5)],'charged_dispatches':5,'complete_cells':[{'cell_id':'cell','eligible_attempt_ids':[str(n)for n in range(5)],'retained':3}]};return raw,rows,original
 def test_positive_carried_overlay_preserves_current_incomplete_and_charge(self):
  raw,rows,original=self.fixture();states={'cell':{'terminal_status':'CAP_EXHAUSTED','charged_attempts':5,'cap':8}}
  with tempfile.TemporaryDirectory()as d:result=m.carried_overlay(Path(d),original,{'status':'REVIEWED_CALIBRATION_EPOCH_ADMITTED'},rows,raw,states)
  self.assertEqual(states['cell']['terminal_status'],'CAP_EXHAUSTED');self.assertEqual(result['cell']['terminal_status'],'COMPLETE_CARRIED_ORIGINAL_PROOF');self.assertEqual(result['cell']['charged_attempts'],5)
 def test_bad_prefix_or_retained_or_epoch_refused(self):
  for attack in ('prefix','retained','epoch'):
   raw,rows,o=self.fixture();manifest={'status':'REVIEWED_CALIBRATION_EPOCH_ADMITTED'}
   if attack=='prefix':raw=b'changed'
   if attack=='retained':rows[-1]['cohort']='conditioning'
   if attack=='epoch':manifest['status']='PENDING'
   with self.assertRaises(ValueError):m.carried_overlay(Path('.'),o,manifest,rows,raw,{'cell':{}})
if __name__=='__main__':unittest.main()

