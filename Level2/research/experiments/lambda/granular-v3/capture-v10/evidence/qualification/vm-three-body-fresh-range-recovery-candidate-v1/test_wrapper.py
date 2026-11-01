"""Finite source-contract/CLI tests; native source context and SDK are NOT executed."""
import hashlib,importlib.util,subprocess,sys,tempfile,unittest
from pathlib import Path
H=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('fresh_range_wrapper',H/'recover.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Wrapper(unittest.TestCase):
 def test_pins_bounds_and_no_upload_or_delete(self):
  self.assertEqual(hashlib.sha256((H/'ranges.py').read_bytes()).hexdigest(),m.RANGES_SHA);self.assertEqual(m.TOTAL_SPOOLS,4275704870);self.assertLess(m.TOTAL_SPOOLS,4*1024**3);self.assertEqual(m.PARTIAL_BYTES,1311878320)
  text=(H/'recover.py').read_text();self.assertNotIn('.put_object(',text);self.assertNotIn('.invoke(',text);self.assertNotIn('.unlink(',text);self.assertIn("retries={'total_max_attempts':1}",text);self.assertIn('with lock(root)',text);self.assertIn('FAILED_STREAM_NO_SUCCESS',text);self.assertIn('EXACT_ROOT_REVIEW_REQUIRED',text)
 def test_fresh_verify_decode_postchecks_before_success(self):
  text=(H/'recover.py').read_text();entry=text.index('proof=z.verify(');decode=text.index("p.old_verifier(root)(fresh",entry);original=text.index('p.assert_sources(root',decode);post=text.index('FINAL_PROTECTED_SOURCE_CHANGED',original);receipt=text.index("p.publish(out/'recovery-receipt.json'",post);self.assertLess(entry,decode);self.assertLess(decode,original);self.assertLess(original,post);self.assertLess(post,receipt);self.assertIn("'single_full_get':False",text);self.assertIn("'unlink_authorized':False",text)
 def test_actual_cli_missing_authority_refuses_before_bootstrap_or_sdk(self):
  with tempfile.TemporaryDirectory()as t:
   r=subprocess.run([sys.executable,'-B',str(H/'recover.py'),'--output','unused'],cwd=t,capture_output=True,text=True);self.assertNotEqual(r.returncode,0);self.assertIn('SUBJECT_REVIEW_REQUIRED',r.stderr);self.assertFalse(list(Path(t).iterdir()))
