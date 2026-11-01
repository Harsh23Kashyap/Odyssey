import importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
s=importlib.util.spec_from_file_location('terminal_review',Path(__file__).with_name('review.py'));r=importlib.util.module_from_spec(s);s.loader.exec_module(r)
class Tests(unittest.TestCase):
 def test_complete_and_partial_vector(self):
  t={'total':1643,'historical_count':1049,'fresh_count':594,'proofs':[{'index':i}for i in range(1643)]};r.vector(t);t['proofs'].pop()
  with self.assertRaisesRegex(ValueError,'COMPLETE_VECTOR'):r.vector(t)
 def test_reordered_vector_refused(self):
  with self.assertRaisesRegex(ValueError,'ORDERED_VECTOR'):r.vector({'total':3,'historical_count':1,'fresh_count':2,'proofs':[{'index':0},{'index':2},{'index':1}]},3,1)
 def test_native_success_and_failed_status(self):
  t={'schema_version':3,'status':'SUCCEEDED','exit_code':0,'operation':'engineering-command','action_id':'a','argv':[],'cwd':'root','inputs':[],'started_utc_ns':1,'completed_utc_ns':2};s=dict(t,status='STARTED');r.native(t,s);t['status']='FAILED'
  with self.assertRaisesRegex(ValueError,'GENUINE_SUCCESS'):r.native(t,s)
 def test_missing_and_failed_terminal_before_producer_import(self):
  with tempfile.TemporaryDirectory()as d,patch.object(r,'ROOT',Path(d).resolve()):
   with patch.object(r.importlib.util,'spec_from_file_location',side_effect=AssertionError('producer import forbidden')):
    with self.assertRaisesRegex(ValueError,'AWAIT_GENUINE_TERMINAL'):r.main()
    p=r.ROOT/f'evidence/actions/{r.AID}';p.mkdir(parents=True);(p/'terminal.json').write_text('{"status":"FAILED"}');(p/'started.json').write_text('{"status":"STARTED"}')
    with self.assertRaisesRegex(ValueError,'GENUINE_SUCCESS'):r.main()
if __name__=='__main__':unittest.main()
