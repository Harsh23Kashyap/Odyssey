import json,runpy,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
SCRIPT=Path(__file__).with_name('resume_after_verified_archive.py')
class ResumeGuards(unittest.TestCase):
 def invoke(self,summary=True,free=60*1024**3,ack=False,valid=True,preflight_error=False):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);folder=root/'evidence/qualification/disk-headroom-recovery-v1';folder.mkdir(parents=True)
   receipt=folder/'receipt.json';receipt.write_text(json.dumps({'full_get_and_reconstruction_verified':valid,'local_prune_completed_ns':1}))
   if summary:(folder/'summary.json').write_text(json.dumps({'receipts':[str(receipt.relative_to(root))]}))
   if ack:
    p=root/'evidence/control/stop-resumed.json';p.parent.mkdir(parents=True);p.write_text('{}')
   calls=[]
   def run(argv,**kwargs):
    calls.append(argv)
    if preflight_error:raise RuntimeError('PREFLIGHT_FAILED')
   with patch('pathlib.Path.cwd',return_value=root),patch('os.kill',side_effect=ProcessLookupError),patch('shutil.disk_usage',return_value=SimpleNamespace(free=free)),patch('subprocess.run',side_effect=run):
    error=None
    try:runpy.run_path(str(SCRIPT),run_name='__main__')
    except RuntimeError as e:error=str(e)
   return calls,error
 def test_missing_archive_summary_blocks(self):
  calls,e=self.invoke(summary=False);self.assertEqual(calls,[]);self.assertIn('ARCHIVE_DID_NOT_COMPLETE',e)
 def test_headroom_blocks(self):
  calls,e=self.invoke(free=48*1024**3-1);self.assertEqual(calls,[]);self.assertIn('DISK_HEADROOM',e)
 def test_existing_ack_blocks(self):
  calls,e=self.invoke(ack=True);self.assertEqual(calls,[]);self.assertIn('EXISTING_ACK',e)
 def test_unverified_receipt_blocks(self):
  calls,e=self.invoke(valid=False);self.assertEqual(calls,[]);self.assertIn('INCOMPLETE_ARCHIVE',e)
 def test_preflight_failure_never_applies(self):
  calls,e=self.invoke(preflight_error=True);self.assertEqual(len(calls),1);self.assertEqual(calls[0][-1],'--preflight');self.assertEqual(e,'PREFLIGHT_FAILED')
 def test_positive_runs_preflight_then_apply_only(self):
  calls,e=self.invoke();self.assertIsNone(e);self.assertEqual([c[-1] for c in calls],['--preflight','--apply']);self.assertEqual(calls[0][:-1],calls[1][:-1]);self.assertIn('bounded-readiness-driver-v4',calls[0][1])
if __name__=='__main__':unittest.main()
