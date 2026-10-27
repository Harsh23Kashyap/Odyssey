from pathlib import Path
import hashlib,importlib.util,json,sys,tempfile,types,unittest,uuid
from unittest.mock import patch
import test_sealed_capture as fixture
s=fixture.s;CAPTURE=fixture.CAPTURE
spec=importlib.util.spec_from_file_location('reserve_privacy_tested',Path(__file__).with_name('reserve_privacy.py'));privacy=importlib.util.module_from_spec(spec);spec.loader.exec_module(privacy)
import actions,archive,controller,archive_auditor_session as client
CLOCK=987654321012345678
class Privacy(unittest.TestCase):
 def root(self,root):
  cfg={'campaign_id':'synthetic','attempt_ceiling':15584,'blocks':{'reserve':dict(s.POLICY,seed=1)},'related_campaign_roots':[]};f=root/'config/campaign.json';f.parent.mkdir(parents=True);f.write_bytes(s.raw_json(cfg));private=root/'evidence/sealed-reserve/synthetic-control';private.mkdir(parents=True);return cfg,private
 def test_actual_shared_budget_and_action_receipts_have_no_public_clocks(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();cfg,private=self.root(root);ledger=root/s.LEDGER;s.append(ledger,{'record_type':'DISPATCH','attempt_id':'synthetic-worker'});audit=lambda row:s.append(root/'evidence/access-audit/reserve-access.jsonl',row)
   with s.sealed_stdio(private),privacy.installed(root,private,audit,controller),patch.object(controller,'shared_allocations',side_effect=lambda r,c,a,x:(a,{})),patch.object(privacy.time,'time_ns',return_value=CLOCK):
    budget=controller.shared_budget_summary(root,cfg);self.assertEqual(budget['query_dispatches'],1)
    receipt=actions.run_action(root,'reserve',['python','campaign.py','--root',str(root),'reserve','--limit','1'],lambda _:{'block':'reserve','state':'PARTIAL','artifact_paths':[ledger]})
   for file in (root/'evidence/actions').rglob('*.json'):
    value=file.read_text();self.assertNotIn('started_utc_ns',value);self.assertNotIn('elapsed_ns',value);self.assertNotIn(str(CLOCK),value)
   value=(root/'evidence/access-audit/reserve-access.jsonl').read_text();self.assertNotIn('utc_ns',value);self.assertNotIn(str(CLOCK),value)
   self.assertIn(str(CLOCK),(private/'native-access-originals.jsonl').read_text());self.assertTrue(list((private/'inner-action-originals').rglob('started.json')))
 def test_actual_terminal_callback_and_admission_writer_preserve_private_original(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();cfg,private=self.root(root);target=root/privacy.ADMISSION;target.parent.mkdir(parents=True);target.write_bytes((CAPTURE/privacy.ADMISSION).read_bytes());spec=importlib.util.spec_from_file_location('actual_admission_synthetic_root',target);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
   sid=str(uuid.uuid4());dispatch={'record_type':'DISPATCH','schema_version':1,'block':'analysis','campaign_id':'synthetic','attempt_id':sid,'package_sha256':'a'*64,'published_function_version':'1'};s.append(module.LEDGER,dispatch)
   original=client.existing_admission_terminal_callback(root,module,expected_ledger_path=module.LEDGER);wrapped=privacy.wrap_terminal(original,root,private)
   with patch.object(module.time,'time_ns',return_value=CLOCK):result=wrapped(sid,'COMPLETED',{'schema_version':1,'session_id':sid,'terminal_status':'COMPLETED','reserve_human_readable':False,'sealed_integrity_only':True,'_sealed_details':{'schema_version':1,'secret_duration_ns':CLOCK}})
   records=[json.loads(x) for x in module.LEDGER.read_bytes().splitlines()];terminal=records[-1];self.assertNotIn('terminal_utc_ns',terminal);self.assertIn('sealed_original',terminal);self.assertNotIn(str(CLOCK),module.LEDGER.read_text());self.assertEqual(result['record'],terminal);self.assertEqual(result['record_sha256'],hashlib.sha256(module.canonical(terminal)+b'\n').hexdigest());self.assertIn(str(CLOCK),(root/terminal['sealed_original']['path']).read_text())
if __name__=='__main__':unittest.main()
