import importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;sys.path.insert(0,str(H))
import protocol as p
import build_context as b
class Context(unittest.TestCase):
 def fixture(self,r):
  packet=r/'packet';packet.mkdir()
  for name in ('build_context.py','install.py','protocol.py','transaction_core.py'):(packet/name).write_text(name)
  rows=[]
  for i in range(23):
   name='python/new'+str(i)+'.py'if i>=20 else 'python/source'+str(i)+'.py';target=r/name;target.parent.mkdir(exist_ok=True)
   if i<20:target.write_text('old'+str(i))
   after=packet/(str(i)+'.py');after.write_text('new'+str(i));rows.append({'active_path':name,'before_ref':p.core.reference(r,target)if i<20 else None,'candidate_ref':p.core.reference(r,after)})
  target=r/'python/calibration_epoch_auditor_review.json';target.write_text('oldpointer');after=packet/'pointer';after.write_text('newpointer');authority={'staged_pointer_ref':p.core.reference(r,after),'projected_native_proof_ref':{'synthetic_fixture_only':True}}
  history=r/'evidence/qualification/granular-complete-controller-model-successor-v1/history/calibration_epoch_auditor_review.json';history.parent.mkdir(parents=True);history.write_bytes(target.read_bytes())
  paths={name:r/'evidence/raw'/(name+'.jsonl')for name in p.BLOCKS};paths['original_stop']=r/'evidence/control/stop-request.json';paths['calibration'].parent.mkdir(parents=True);paths['calibration'].write_text('{"record_type":"DISPATCH","attempt_id":"a"}\n{"record_type":"OUTCOME","attempt_id":"a"}\n');paths['original_stop'].parent.mkdir();paths['original_stop'].write_text('stop')
  freeze=r/'evidence/source/freeze.json';freeze.parent.mkdir(parents=True,exist_ok=True);freeze.write_text('{}');receipt=r/'receipt.json';receipt.write_text(json.dumps({'result':{'state':'CAPTURE_COMPLETE'}}));campaign=types.SimpleNamespace(require_gate=lambda root,name:{'receipt_path':'receipt.json'});archive=types.SimpleNamespace(verify_sources=lambda root:'source');plan={'source_files':rows,'changed_paths':[x['active_path']for x in rows]}
  return packet,plan,authority,paths,campaign,archive
 def test_builder24operations_three_creates_and_stale_source_refused(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();packet,plan,authority,paths,campaign,archive=self.fixture(r)
   with patch.dict(sys.modules,{'campaign':campaign,'archive':archive}),patch.object(b,'source_authority',return_value=(plan,authority)),patch.object(b,'validate_repair_resolution',return_value={'SYNTHETIC_ONLY':True}),patch.object(b,'fresh_budget',return_value={'charged':123}),patch.object(b,'protected_paths',return_value=paths),patch.object(b,'free',return_value=p.MIN_FREE+1),patch.object(b,'HERE',packet),patch.object(b,'__file__',str(packet/'build_context.py')):
    out='evidence/qualification/prequalification-controller-repair-contexts/new/context.json';ref=b.build(r,out,{'fixture':True});context=json.loads((r/out).read_bytes());self.assertEqual(len(context['operations']),24);self.assertEqual([x['operation']for x in context['operations']].count('CREATE'),3);self.assertEqual(context['operations'][-1]['target'],'python/calibration_epoch_auditor_review.json');self.assertEqual(context['purpose'],p.PURPOSE);self.assertFalse(context['scientific_gate_waiver']);self.assertTrue(context['all_query_attempts_settled']);self.assertEqual(set(context['post_repair_gates']),set(p.POST_REPAIR_GATES))
    (r/plan['source_files'][0]['active_path']).write_text('changed')
    with self.assertRaises(ValueError):b.build(r,'evidence/qualification/prequalification-controller-repair-contexts/other/context.json',{'fixture':True})
 def test_capture_pending_or_orphan_and_live_ack_refused(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();packet,plan,authority,paths,campaign,archive=self.fixture(r);before=p.capture_state(r,paths);paths['calibration'].write_text('{"record_type":"DISPATCH","attempt_id":"a"}\n')
   with self.assertRaisesRegex(ValueError,'PENDING_OR_ORPHAN'):p.capture_state(r,paths)
   paths['calibration'].write_text('');(r/'evidence/control/stop-resumed.json').write_text('{}')
   with self.assertRaisesRegex(ValueError,'LIVE_ACK'):p.capture_state(r,paths)
 def test_repair_requires_real_resolution_instead_of_qualification_green(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();packet,plan,authority,paths,campaign,archive=self.fixture(r)
   with patch.dict(sys.modules,{'campaign':campaign,'archive':archive}),patch.object(b,'source_authority',return_value=(plan,authority)),patch.object(b,'validate_repair_resolution',side_effect=ValueError('MISSING_REAL_REPAIR_RESOLUTION')),patch.object(b,'free',return_value=p.MIN_FREE+1):
    with self.assertRaisesRegex(ValueError,'MISSING_REAL_REPAIR_RESOLUTION'):b.build(r,'evidence/qualification/prequalification-controller-repair-contexts/new/context.json',{})
   self.assertFalse((r/'evidence/qualification/prequalification-controller-repair-contexts/new/context.json').exists())
 def test_projected_proof_requires_actual_terminal_output_and_exact_future_subject(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();inv={'path':'inventory','sha256':'i','bytes':1};pointer={'path':'pointer','sha256':'p','bytes':1}
   artifact=r/'artifact.json';artifact.write_text(json.dumps({'native_input_count':24413,'native_inputs_equal':True,'composition_inventory_ref':inv,'staged_pointer_ref':pointer}));ar=p.core.reference(r,artifact)
   terminal=r/'terminal.json';terminal.write_text(json.dumps({'status':'SUCCEEDED','outputs':[ar]}));descriptor=r/'proof.json'
   def descriptor_ref():
    descriptor.write_text(json.dumps({'composition_inventory_ref':inv,'staged_pointer_ref':pointer,'proof_artifact_ref':ar,'action_terminal_ref':p.core.reference(r,terminal)}));return p.core.reference(r,descriptor)
   p.validate_projected_proof(r,descriptor_ref(),inv,pointer)
   terminal.write_text(json.dumps({'status':'SUCCEEDED','outputs':[]}))
   with self.assertRaisesRegex(ValueError,'NOT_ACTION_BOUND'):p.validate_projected_proof(r,descriptor_ref(),inv,pointer)
   terminal.write_text(json.dumps({'status':'FAILED','outputs':[ar]}))
   with self.assertRaisesRegex(ValueError,'ACTUAL_PROJECTED_ACTION'):p.validate_projected_proof(r,descriptor_ref(),inv,pointer)
 def test_exact_core_retained_and_reserve_budget_metadata_guard(self):
  self.assertEqual(p.sha((H/'transaction_core.py').read_bytes()),p.CORE_SHA)
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();(r/'config').mkdir();(r/'config/campaign.json').write_text('{}');f=r/'evidence/raw/reserve.jsonl';f.parent.mkdir(parents=True);f.write_text('never read')
   fake=types.SimpleNamespace(campaign_roots=lambda *x:[r],shared_budget_summary=lambda *x:self.fail('must not read protected budget'))
   with patch.dict(sys.modules,{'controller':fake}):
    with self.assertRaisesRegex(ValueError,'PROTECTED_LEDGER_MUST_REMAIN_ABSENT'):p.fresh_budget(r)
if __name__=='__main__':unittest.main()
