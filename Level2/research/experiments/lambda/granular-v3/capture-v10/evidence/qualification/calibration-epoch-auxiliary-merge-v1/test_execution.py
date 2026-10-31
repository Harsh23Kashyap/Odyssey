"""Execute original candidate control flow with fake SDK, no production tree reads."""
import ast,copy,hashlib,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'candidate'))
import auxiliary_roles as roles

def extract(name,env):
 t=ast.parse((HERE/'candidate/controller.py').read_text());n=next(n for n in t.body if getattr(n,'name',None)==name);exec(compile(ast.Module(body=[n],type_ignores=[]),'candidate/controller.py','exec'),env);return env[name]

class Execution(unittest.TestCase):
 def test_full_runblock_fake_sdk_and_real_cellstate(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);(root/'evidence/orders').mkdir(parents=True);(root/'config').mkdir()
   cells=[{'cell_id':x,'query':x,'template_id':x,'memory_mb':1769,'scale_factor':1,'target_partitions':1,'auxiliary_kind':'operator' if x=='T01' else 'output'} for x in ('T01','W1')]
   (root/'evidence/orders/auxiliary.json').write_text(json.dumps(cells));(root/'config/workloads.json').write_text('{}');(root/'evidence/orders/auxiliary-storage-guard.json').write_text('{}')
   gen=types.SimpleNamespace(source_freeze_sha256='main-source',build_manifest_sha256='main-build',worker_package_sha256='main',telemetry_layer_sha256='layer',function_prefix='main')
   def row(name,package):return {'memory_mb':1769,'function_name':name,'version':'1','package_sha256':package,'telemetry_layer_arn':'arn','telemetry_layer_sha256':'layer'}
   main=row('main','main');new=row('bounded','bounded');out={'manifest':{'package_sha256':'bounded','telemetry_layer_sha256':'layer','function_prefix':'bounded'},'functions':{1769:new}}
   selections={c['cell_id']:{'role':'auxiliary_t' if c['cell_id']=='T01' else 'output','deployment':new,'role_manifest_sha256':c['cell_id']} for c in cells}
   sdk=types.SimpleNamespace(calls=[])
   def get(**kw):sdk.calls.append(kw);return {'name':kw['FunctionName']}
   sdk.get_function_configuration=get;attempts=[];validations=[]
   def execute(root,cfg,block,cell,state,client,s3,deployment,**kw):
    attempts.append((cell['cell_id'],deployment,kw['worker_selection']['role']));i=cell['cell_id'];state.consume({'record_type':'DISPATCH','attempt_id':i});r={'record_type':'OUTCOME','attempt_id':i,'qualification':{'benchmark_eligible':True},'observation':{'process_uuid':'p'},'cohort':'readiness'};state.consume(r);return r
   env={'Path':Path,'json':json,'calibration_epoch_view':lambda *a:None,'verify_sources':lambda r:None,'ledger_path':lambda r,b:r/'ledger','read_records':lambda p:[],'build_artifact_path':lambda *a:root/'unused','platform_capture_mode':lambda c:'cloudwatch_only','resolve_controller_generation':lambda *a,**k:(gen,None),'deployment_generation_cohort':lambda *a,**k:None,'session_clients':lambda c:(None,sdk,None,None),'digest':lambda p:'sha','validate_function':lambda actual,expected,package:validations.append((actual,package)),'function_config':lambda *a:a,'storage_guard_catalog':lambda *a:{'default_bytes':1,'allowance_bytes':{},'semantics':'fixture'},'create_archive_auditor_client':lambda *a:None,'shared_dispatch_count':lambda *a:0,'stop_requested':lambda *a:False,'assert_dispatch_budget':lambda *a:{'total_dispatches':0},'execute_attempt':execute,'is_partial_audit_incomplete_outcome':lambda *a:False,'unexpected_recorder_failure':lambda *a:None,'close_auditor_after_partial_outcome':lambda *a:None}
   extract('CellState',env);run=extract('run_block',env)
   dep=types.ModuleType('deployment_generation');dep.resolve_generation=lambda:None;dep.load_generation_index=lambda *a:{'functions':[main],'telemetry_layer':{'arn':'arn'}}
   remote=types.ModuleType('remote_archive');remote.CacheHoldError=type('CacheHoldError',(Exception,),{});remote.enabled=lambda c:False
   with patch.dict(sys.modules,{'deployment_generation':dep,'remote_archive':remote}),patch.object(__import__('worker_roles'),'verify_output_runtime_configuration',return_value=True),patch.object(roles,'load_auxiliary_roles',return_value=(out,{})),patch.object(roles,'role_bindings_for_order',return_value=selections):
    result=run(root,{'blocks':{'auxiliary':{'cap':1,'conditioning':0,'retained':1}}},'auxiliary',limit=2)
   self.assertEqual(result['new_attempts'],2);self.assertEqual(result['completed_cells'],2);self.assertEqual(attempts,[('T01',new,'auxiliary_t'),('W1',new,'output')]);self.assertEqual([r['FunctionName'] for r in sdk.calls],['main','bounded']);self.assertEqual([r[1] for r in validations],['main'])
 def test_real_cohort_separates_t_and_w_and_rejects_old_main(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);(root/'evidence/build').mkdir(parents=True);(root/'evidence/build/manifest.json').write_text('{}')
   gen=types.SimpleNamespace(source_freeze_sha256='s',build_manifest_sha256='b',worker_package_sha256='main',telemetry_layer_sha256='l',function_prefix='main')
   cells=[{'cell_id':'T','memory_mb':1769},{'cell_id':'W','memory_mb':1769}]
   bindings={key:{'role':role,'role_manifest_sha256':key+'manifest','deployment':{'memory_mb':1769,'function_name':'bounded','version':'1','package_sha256':'bounded'}} for key,role in [('T','auxiliary_t'),('W','output')]}
   rows=[]
   for key in ('T','W'):
    rows += [{'record_type':'DISPATCH','attempt_id':key,'cell_id':key,'deployment_identity':{'function_name':'bounded','version':'1','package_sha256':'bounded','role':bindings[key]['role'],'role_manifest_sha256':key+'manifest'}},{'record_type':'OUTCOME','attempt_id':key}]
   env={'Path':Path,'json':json,'calibration_epoch_view':lambda *a:None,'build_artifact_path':lambda *a:root/'unused','platform_capture_mode':lambda c:'cloudwatch_only'}
   dep=types.ModuleType('deployment_generation');dep.load_generation_index=lambda *a:{'functions':[{'memory_mb':1769,'function_name':'main','version':'old','package_sha256':'main'}]}
   f=extract('deployment_generation_cohort',env)
   with patch.dict(sys.modules,{'deployment_generation':dep}):
    result=f(root,{},'auxiliary',cells,rows,generation_override=gen,role_bindings=bindings)
    self.assertEqual(result['current_attempt_ids'],{'T','W'});self.assertEqual(set(result['identity']['role_generations']),{'output','auxiliary_t'})
    old=copy.deepcopy(rows);old[0]['deployment_identity']={'function_name':'main','version':'old','package_sha256':'main'}
    with self.assertRaisesRegex(RuntimeError,'RESTART_REVIEW_REQUIRED'):f(root,{},'auxiliary',cells,old,require_restart_review=True,generation_override=gen,role_bindings=bindings)
 def test_normal_qualification_dispatch_issues_manifest_artifact_without_changing_default(self):
  tree=ast.parse((HERE/'candidate/campaign.py').read_text());node=next(n for n in tree.body if getattr(n,'name',None)=='dispatch');env={'qualify_capture':lambda *a:{'artifact_paths':['ordinary'],'status':'PASSED'}};exec(compile(ast.Module(body=[node],type_ignores=[]),'candidate/campaign.py','exec'),env)
  with patch.object(roles,'qualification_artifacts',return_value=['Tmanifest']) as helper:
   default=env['dispatch'](types.SimpleNamespace(command='qualification'),Path('/synthetic'),{},None);self.assertEqual(default,{'artifact_paths':['ordinary'],'status':'PASSED'});helper.assert_not_called()
   explicit=env['dispatch'](types.SimpleNamespace(command='qualification',auxiliary_role_manifest=Path(roles.T_MANIFEST)),Path('/synthetic'),{},None);self.assertEqual(explicit['artifact_paths'],['ordinary','Tmanifest']);helper.assert_called_once()
 def test_external_gate_requires_exact_original_receipt_pin(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);p=root/roles.T_MANIFEST;p.parent.mkdir(parents=True);p.write_text('{}');receipt=root/'receipt.json'
   ref={'path':roles.T_MANIFEST,'sha256':roles.sha(p)};receipt.write_text(json.dumps({'status':'SUCCEEDED','inputs':[ref],'outputs':[]}));gate={'receipt_path':'receipt.json','receipt_sha256':roles.sha(receipt)}
   campaign=types.ModuleType('campaign');campaign.require_gate=lambda *a:gate
   with patch.dict(sys.modules,{'campaign':campaign}):
    self.assertEqual(roles.require_t_gate_binding(root),ref);p.write_text('{"changed":true}')
    with self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):roles.require_t_gate_binding(root)
if __name__=='__main__':unittest.main()
