"""Consumer-signature wiring tests, using explicit synthetic operation doubles."""
import importlib.util,json,tempfile,unittest,shutil,sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch,create_autospec
H=Path(__file__).resolve().parent
R=H.parents[2]
sys.path.insert(0,str(R/'python'))
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
class Operations(unittest.TestCase):
 def test_all_positive_operations_use_actual_source_verifier_signature(self):
  archive=load('actual_archive_signature',R/'python/archive.py')
  for command in ('model-freeze4','model-report4','model-replay4'):
   with self.subTest(command=command),tempfile.TemporaryDirectory()as tmp:
    root=Path(tmp);(root/'config').mkdir();(root/'config/preinvoke-catalog.json').write_text('{"cells":{}}');(root/'authority.json').write_text('{"report_path":"results/report.json"}');(root/'aux.json').write_text('{}');(root/'results').mkdir();(root.resolve()/'results/report.json').write_text('{}')
    o=load('positive_operations_'+command,H/'operations_hook.py');p=o.p
    verifier=create_autospec(archive.verify_sources,return_value='verified');gates=[]
    def gate(root,which):gates.append(which)
    args=SimpleNamespace(command=command,manifest=Path('authority.json'),aux_model_input_manifest=Path('aux.json'))
    with patch.object(p,'scientific_legacy',return_value=object()),patch.object(p.c,'verified_main_store',return_value=object()),patch.object(p,'freeze_discovery',return_value={'model_sha256':'a'*64}),patch.object(p.m,'write_immutable'),patch.object(p.m,'load',return_value={}),patch.object(p.m,'validate',return_value=object()),patch.object(p,'evaluate_once',return_value={'ok':True}),patch.object(p,'replay_archive',return_value={'ok':True}):
     result=o.execute(args,root,{},root,gate,verifier)
    verifier.assert_called_once_with(root);self.assertEqual(gates,list(o.COMMAND_GATES[command]));self.assertEqual(result['worker_invocations'],0)
 def test_report_escape_refuses_before_evaluation(self):
  for path in ('../outside.json','/tmp/outside.json','sealed-reserve/report.json'):
   with self.subTest(path=path),tempfile.TemporaryDirectory()as tmp:
    root=Path(tmp);(root/'config').mkdir();(root/'config/preinvoke-catalog.json').write_text('{"cells":{}}');(root/'authority.json').write_text(json.dumps({'report_path':path}));o=load('escape_operations',H/'operations_hook.py');p=o.p
    def verify(root):return 'verified'
    def gate(root,name):return None
    with patch.object(p,'scientific_legacy',return_value=object()),patch.object(p.c,'verified_main_store',return_value=object()),patch.object(p.m,'load',return_value={}),patch.object(p.m,'validate',return_value=object()),patch.object(p,'evaluate_once')as evaluation:
     with self.assertRaises(ValueError):o.execute(SimpleNamespace(command='model-report4',manifest=Path('authority.json')),root,{},root,gate,verify)
     evaluation.assert_not_called();self.assertFalse((root/'evidence/models/evaluation-claims').exists())
 def test_output_alias_escape_and_safe_nested_destination(self):
  p=load('output_guard',H/'pipeline.py')
  with tempfile.TemporaryDirectory()as tmp,tempfile.TemporaryDirectory()as outside:
   root=Path(tmp);(root/'alias').symlink_to(outside,target_is_directory=True)
   with self.assertRaisesRegex(ValueError,'OUTPUT_ESCAPES_ROOT'):p.scoped_output(root,'alias/report.json',True)
   self.assertEqual(p.scoped_output(root,'results/new/report.json',True),root.resolve()/'results/new/report.json')
 def test_installed_package_closed_science_and_output_boundary(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp);dest=root/'python/model_production_adapter';shutil.copytree(H,dest,ignore=shutil.ignore_patterns('history','combined-proposal*','__pycache__'));(dest/'__init__.py').touch();sys.path.insert(0,str(root/'python'))
   try:
    import model_production_adapter.operations_hook as operation
    science=operation.p.scientific_legacy(root);self.assertTrue(Path(science.__file__).resolve().is_relative_to(dest.resolve()));self.assertEqual(operation.p.scoped_output(root,'results/report.json',True),root.resolve()/'results/report.json')
   finally:
    sys.path.remove(str(root/'python'))
    for name in list(sys.modules):
     if name=='model_production_adapter'or name.startswith('model_production_adapter.'):del sys.modules[name]
 def test_relocated_actual_synthetic_lifecycle(self):
  with tempfile.TemporaryDirectory()as tmp:
   dest=Path(tmp)/'python/model_production_adapter';shutil.copytree(H,dest,ignore=shutil.ignore_patterns('history','combined-proposal*','__pycache__'));(dest/'__init__.py').touch();sys.path.insert(0,str(dest.parent))
   try:
    import model_production_adapter.pipeline as relocated
    fixture=load('relocated_lifecycle_fixture',H/'test_pipeline.py');fixture.p=relocated
    case=fixture.Pipeline('test_temp_campaign_ingest_freeze_dispatch_evaluate_report_replay');case.test_temp_campaign_ingest_freeze_dispatch_evaluate_report_replay()
   finally:
    sys.path.remove(str(dest.parent))
    for name in list(sys.modules):
     if name=='model_production_adapter'or name.startswith('model_production_adapter.'):del sys.modules[name]
 def test_enum_rejection_before_any_path_reads(self):
  o=load('enum_operation_pipeline',H/'pipeline.py');excluded=load('enum_excluded_issuer',H/'excluded.py')
  for mode in ('UNKNOWN','native_capture',None,True):
   with self.subTest(mode=mode):
    with self.assertRaisesRegex(ValueError,'EVIDENCE_MODE_ENUM'):o.validate_native_sidecar('/missing',{}, {},mode)
    with self.assertRaisesRegex(ValueError,'EVIDENCE_MODE_ENUM'):excluded.issue('/missing',{},'x',{}, {},{},evidence_mode=mode)
 def test_original_admitted_terminal_is_unique_and_immutable(self):
  issuer=load('admitted_session_issuer',H/'native_issuer.py');p=issuer.p
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp);sid='session-fixture';relative='evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl';path=root/relative;path.parent.mkdir(parents=True);terminal_path='evidence/session-terminals/'+sid+'.json';target=root/terminal_path;target.parent.mkdir(parents=True);target.write_text(json.dumps({'session_id':sid,'terminal_status':'PARTIAL'}));ref={'path':terminal_path,'sha256':p.file_sha(target),'bytes':target.stat().st_size};dispatch={'record_type':'DISPATCH','attempt_id':sid,'package_sha256':'a'*64,'published_function_version':'1'};raw=(json.dumps(dispatch,sort_keys=True)+'\n').encode();import hashlib
   outcome={'record_type':'OUTCOME','attempt_id':sid,'session_id':sid,'terminal_status':'PARTIAL','package_sha256':'a'*64,'published_function_version':'1','dispatch_sha256':hashlib.sha256(raw).hexdigest(),'evidence_path':terminal_path,'evidence_sha256':ref['sha256']};terminalraw=(json.dumps(outcome)+'\n').encode();path.write_bytes(raw+terminalraw);terminal,proof=issuer.admitted_terminal(root,{'session_id':sid},ref);self.assertEqual(terminal['terminal_status'],'PARTIAL');self.assertIn('terminal_line_sha256',proof);self.assertNotIn('ledger_sha256',proof)
   substitute=dict(ref,path='evidence/substitute.json');(root/substitute['path']).write_bytes(target.read_bytes())
   with self.assertRaisesRegex(ValueError,'NATIVE_CANONICAL_ADMITTED_TERMINAL'):issuer.admitted_terminal(root,{'session_id':sid},substitute)
   with self.assertRaisesRegex(ValueError,'NATIVE_CANONICAL_ADMITTED_TERMINAL'):issuer.admitted_terminal(root,{'session_id':sid},dict(ref,sha256='f'*64))
   path.write_bytes(raw+terminalraw+terminalraw)
   with self.assertRaisesRegex(ValueError,'NATIVE_UNIQUE_AUDITOR_TERMINAL_ADMISSION'):issuer.admitted_terminal(root,{'session_id':sid},ref)
if __name__=='__main__':unittest.main()
