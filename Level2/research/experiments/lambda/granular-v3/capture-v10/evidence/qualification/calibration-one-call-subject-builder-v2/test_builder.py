"""Source-only isolated fixtures. No real epoch, subject, review, ACK or cloud use."""
import ast,hashlib,importlib.util,json,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
builder=module('subject_builder',HERE/'prepare_subject.py');runner=module('subject_runner',ROOT/builder.RUNNER)

class Builder(unittest.TestCase):
 def fixture(self,root):
  def write(path,raw=b'{}'):
   p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw);return builder.reference(root,p)
  for name in ('config/campaign.json','evidence/source/freeze.json','evidence/build/manifest.json','evidence/orders/calibration.json'):write(name)
  source=builder.reference(root,'evidence/source/freeze.json')['sha256'];build=builder.reference(root,'evidence/build/manifest.json')['sha256'];directory=f'evidence/deployment/generations/{source}/{build}'
  refs={k:write(path) for k,path in [('native_equivalence_ref',directory+'/equivalence.json'),('native_equivalence_action_ref',directory+'/equivalence-action.json'),('deployment_index_ref',directory+'/index.json'),('config_ref','config/campaign.json'),('source_freeze_ref','evidence/source/freeze.json'),('build_manifest_ref','evidence/build/manifest.json')]}
  manifest=dict(refs,generation={'source_freeze_sha256':source,'build_manifest_sha256':build,'synthetic_fixture':True});write(directory+'/calibration-epoch.json',json.dumps(manifest).encode())
  for gate in builder.GATES:write('evidence/actions/'+gate+'/terminal.json');write('evidence/gates/'+gate+'.json',json.dumps({'receipt_path':'evidence/actions/'+gate+'/terminal.json'}).encode())
  write(builder.RUNNER,(ROOT/builder.RUNNER).read_bytes());write(runner.CONDITIONS,(ROOT/runner.CONDITIONS).read_bytes());write('python/controller.py',(ROOT/'python/controller.py').read_bytes());write('evidence/control/stop-request.json',(ROOT/'evidence/control/stop-request.json').read_bytes())
  campaign=types.SimpleNamespace(gate_path=lambda r,g:r/'evidence/gates'/(g+'.json'),require_gate=lambda r,g:{'synthetic':g})
  return campaign,directory
 def test_all_actual_gate_paths_collected_including_operator_receipt(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();campaign,directory=self.fixture(root);identity,refs=builder.collect_context(root,campaign,runner);paths={r['path'] for r in refs}
   self.assertIn('evidence/gates/operator-mapping.json',paths);self.assertIn('evidence/actions/operator-mapping/terminal.json',paths);self.assertIn(directory+'/index.json',paths);self.assertIn(directory+'/equivalence-action.json',paths)
 def test_missing_operator_or_epoch_prevents_proposal(self):
  for kind in ('operator','epoch'):
   with tempfile.TemporaryDirectory() as d:
    root=Path(d).resolve();campaign,directory=self.fixture(root)
    target=root/('evidence/gates/operator-mapping.json' if kind=='operator' else directory+'/calibration-epoch.json');target.unlink()
    with self.assertRaisesRegex(ValueError,'ACTUAL_GATE_REQUIRED|ACTUAL_EPOCH_REQUIRED'):builder.collect_context(root,campaign,runner)
    self.assertFalse((root/'evidence/control/stop-resumed.json').exists())
 def test_proposal_hash_matches_runner_encoding_without_approval_or_ack(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();campaign,_=self.fixture(root);state={'charged_attempt_ids':['synthetic'],'carried_cell_ids':[],'current_attempt_ids':[],'budget':{'synthetic_only':True}}
   called=[];campaign.require_gate=lambda r,g:called.append(g)
   with patch.object(builder,'capture_preflight',return_value=lambda *a:({},state)):
    subject,actual=builder.propose(root,runner,campaign,None,'a'*32)
   self.assertEqual(called,['operator-mapping']);self.assertEqual(subject['native_state_sha256'],runner.digest(runner.encoded(state)));self.assertEqual(subject['command'],['calibration','--root',str(root),'--limit','1']);self.assertNotIn('review',subject);self.assertFalse((root/'evidence/control/stop-resumed.json').exists())
 def test_capture_defers_only_terminal_state_comparison(self):
  text=(ROOT/builder.RUNNER).read_text();original=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name=='native_preflight')
  captured=[]
  original_compile=compile
  def compiling(source,filename,mode,*a,**kw):
   if filename=='pinned_native_preflight_for_subject':captured.append(source)
   return original_compile(source,filename,mode,*a,**kw)
  with patch('builtins.compile',side_effect=compiling):builder.capture_preflight(runner,text)
  self.assertEqual(len(captured),1)
  transformed=captured[0].body[0]
  self.assertEqual([ast.dump(n,include_attributes=False) for n in transformed.body[:-1]],[ast.dump(n,include_attributes=False) for n in original.body[:-2]])
  self.assertEqual(ast.dump(transformed.body[-1],include_attributes=False),ast.dump(ast.parse('return cfg,state').body[0],include_attributes=False))
  modified=text.replace("need(digest(encoded(state))==subject['native_state_sha256'],'ONE_CALL_NATIVE_STATE_CHANGED')","need(True,'changed')")
  with self.assertRaisesRegex(ValueError,'TERMINAL_CHECK_CHANGED'):builder.capture_preflight(runner,modified)
 def test_wrong_runner_and_protected_reference_fail_closed(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();campaign,_=self.fixture(root);(root/builder.RUNNER).write_text('# changed')
   with self.assertRaisesRegex(ValueError,'RUNNER_CHANGED'):builder.load_runner(root)
   with self.assertRaisesRegex(ValueError,'PROTECTED_PATH'):builder.reference(root,'evidence/sealed-reserve/do-not-open')
 def test_output_traversal_rejected_before_import_or_any_creation(self):
  with tempfile.TemporaryDirectory() as d:
   parent=Path(d).resolve();root=parent/'root';root.mkdir();outside=parent/'outside'
   relative=Path('evidence/qualification/calibration-one-call-subjects/../../../../outside/payload.json')
   for output in (relative,root/relative):
    with self.subTest(output=str(output)),patch.object(builder,'load_runner',side_effect=AssertionError('must reject before imports')):
     with self.assertRaisesRegex(ValueError,'OUTPUT_TRAVERSAL'):builder.prepare(root,output,write=True)
    self.assertFalse(outside.exists());self.assertEqual(list(root.iterdir()),[])
 def test_output_symlink_ancestor_and_outside_absolute_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   parent=Path(d).resolve();root=parent/'root';root.mkdir();outside=parent/'outside';outside.mkdir();namespace=root/'evidence/qualification/calibration-one-call-subjects';namespace.parent.mkdir(parents=True);namespace.symlink_to(outside,target_is_directory=True)
   with self.assertRaisesRegex(ValueError,'OUTPUT_SYMLINK'):builder.validate_output(root,namespace/'payload.json')
   self.assertFalse((outside/'payload.json').exists())
   with self.assertRaisesRegex(ValueError,'OUTSIDE_ROOT'):builder.validate_output(root,outside/'payload.json')
   self.assertEqual(list(outside.iterdir()),[])
if __name__=='__main__':unittest.main()
