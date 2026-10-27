from pathlib import Path
import copy,hashlib,importlib.util,json,sys,tempfile,types,unittest,contextlib
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;CAPTURE=HERE.parents[2];sys.path.insert(0,str(CAPTURE/'python'))
import actions,campaign as active

def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
p=load('promotion_candidate',HERE/'model_promotion.py')
class Promotion(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  helpers=load('promotion_synthetic_helpers',CAPTURE/'evidence/qualification/analysis-generation-v1/tests/test_analysis_generation.py');d=helpers.d;package=helpers.PACKAGE
  with d.source_modules(package/'source') as trainer:
   data=[helpers.row(trainer,i) for i in range(15)]
   with patch.object(trainer,'stress_diagnostics',return_value={'status':'SYNTHETIC_ONLY'}):b=trainer.freeze(data,analysis_source_root=package/'source',created_utc='2000-01-01T00:00:00+00:00')
   b=d.finish_bundle(trainer,b,data,[],{'generation_id':'synthetic'})
   cls.bundle=b;cls.sample=data[0]
 def fixture(self,root):
  cfg={'campaign_id':'synthetic-campaign','application_timing_contract':'LEGACY_PREFIX_TIMING','related_campaign_roots':[]}
  for rel in p.REQUIRED:
   f=root/rel;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b'{}')
  (root/'python/models.py').write_bytes((CAPTURE/'python/models.py').read_bytes());(root/'config/campaign.json').write_bytes(p.canonical(cfg))
  pins={rel:p.sha(root/rel) for rel in p.REQUIRED}
  gates={}
  for name in p.GATES:
   receipt=root/'evidence/actions'/name/'terminal.json';receipt.parent.mkdir(parents=True);receipt.write_bytes(p.canonical({'status':'SUCCEEDED'}))
   gate={'name':name,'receipt_path':str(receipt.relative_to(root)),'receipt_sha256':p.sha(receipt)};path=root/'evidence/gates'/(name+'.json');path.parent.mkdir(exist_ok=True);path.write_bytes(p.canonical(gate));pins[str(path.relative_to(root))]=p.sha(path);pins[gate['receipt_path']]=gate['receipt_sha256'];gates[name]=gate
  gen=root/'evidence/analysis-generations/synthetic';(gen/'model').mkdir(parents=True);model=copy.deepcopy(self.bundle);(gen/'model/frozen.json').write_bytes(p.canonical(model))
  admission=root/'evidence/analysis-admission.json';admission.write_bytes(b'{}');gm={'status':'OFFLINE_DISCOVERY_GENERATION_FROZEN','admission_sha256':p.sha(admission),'generation_id':'synthetic','files':{'model/frozen.json':p.sha(gen/'model/frozen.json')},'model_sha256':model['model_sha256'],'record_blocks':['discovery','auxiliary'],'confirmation_access':False,'reserve_access':False};(gen/'generation-manifest.json').write_bytes(p.canonical(gm))
  manifest={'schema_version':1,'status':'ROOT_REVIEWED_DISCOVERY_MODEL_PROMOTION','reviewer':'synthetic-test','campaign_id':cfg['campaign_id'],'capture_files':pins,'gates':list(p.GATES),'record_blocks':['discovery','auxiliary'],'source_closure_sha256':'synthetic-source-closure','weight_policy_sha256':'synthetic-weight-policy','analysis_driver_sha256':p.DRIVER_SHA,'analysis_admission':{'path':str(admission.relative_to(root)),'sha256':p.sha(admission)},'generation_path':str(gen.relative_to(root)),'generation_manifest_sha256':p.sha(gen/'generation-manifest.json'),'model_file_sha256':p.sha(gen/'model/frozen.json'),'model_sha256':model['model_sha256'],'confirmation_access':False,'reserve_access':False};mp=root/'promotion.json';mp.write_bytes(p.canonical(manifest))
  def gate_check(r,n):
   g=gates[n];self.assertEqual(p.sha(root/g['receipt_path']),g['receipt_sha256']);self.assertEqual(p.sha(root/'evidence/gates'/(n+'.json')),pins['evidence/gates/'+n+'.json']);return g
  api=types.SimpleNamespace(configuration=lambda _:json.loads((root/'config/campaign.json').read_bytes()),require_gate=gate_check)
  job=types.SimpleNamespace(value={'capture_files':pins,'campaign_id':cfg['campaign_id'],'generation_id':'synthetic','source_closure_sha256':'synthetic-source-closure','weight_policy_sha256':'synthetic-weight-policy'},manifest_sha=p.sha(admission),output=gen,preflight=lambda:None,validate_archived_closure=lambda:None)
  def replay():
   report={'status':'OFFLINE_DISCOVERY_MODEL_REPRODUCED','model_sha256':manifest['model_sha256'],'confirmation_access':False,'reserve_access':False};(gen/'replay-work').mkdir();(gen/'replay-work/reproduction.json').write_bytes(p.canonical(report));return report
  job.replay=replay;driver=types.SimpleNamespace(AnalysisGeneration=lambda *a:job)
  runtime=load('promotion_fixture_runtime',root/'python/models.py')
  return mp,manifest,api,job,driver,runtime
 def test_byte_preserving_real_runtime_receipt_and_ordinary_freeze_gate(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();mp,v,api,job,driver,runtime=self.fixture(root);candidate=load('promotion_campaign_candidate',HERE/'campaign.candidate.py');directory=root/'evidence/promotion-action';directory.mkdir()
   args=types.SimpleNamespace(command='freeze',model_promotion_manifest=Path('promotion.json'),model_promotion_sha=p.sha(mp))
   with tempfile.TemporaryDirectory() as outside,contextlib.chdir(outside),patch.object(p,'load_driver',return_value=driver),patch.dict(sys.modules,{'models':runtime,'model_promotion':p}),patch.object(candidate,'configuration',side_effect=api.configuration),patch.object(candidate,'require_gate',side_effect=api.require_gate):
    receipt=actions.run_action(root,'freeze',['synthetic-freeze'],lambda _:candidate.dispatch(args,root,api.configuration(root),directory))
   active.mark_gate(root,'freeze',receipt);active.require_gate(root,'freeze')
   self.assertEqual((root/'evidence/models/frozen.json').read_bytes(),(job.output/'model/frozen.json').read_bytes());runtime.validate_bundle(json.loads((root/'evidence/models/frozen.json').read_bytes()))
   sample=self.sample;snapshot={'campaign_id':'synthetic-campaign','block':'confirmation','cell_id':'fixture','attempt_id':'synthetic','feature_snapshots':{'preinvoke':{'availability':'PREINVOKE','available_at':'PREINVOKE','values':sample['features'],'nodes':sample['nodes']}}};r=runtime.receipt(self.bundle,snapshot);self.assertEqual(r['model_sha256'],v['model_sha256'])
   (root/'evidence/models/frozen.json').write_bytes(b'changed')
   with self.assertRaisesRegex(ValueError,'GATE_OUTPUT_CHANGED'):active.require_gate(root,'freeze')
 def test_pending_or_stale_gate_stops_before_driver_or_population(self):
  for kind in ('pending','gate'):
   with self.subTest(kind=kind),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve();mp,v,api,job,driver,runtime=self.fixture(root)
    if kind=='pending':v['status']='PENDING_ROOT_REVIEW';mp.write_bytes(p.canonical(v))
    else:(root/'evidence/gates/discovery.json').write_bytes(b'changed')
    with patch.object(p,'load_driver',side_effect=AssertionError('must not load analysis')),self.assertRaises(ValueError):p.preflight(root,mp,p.sha(mp),api)
 def test_confirmation_and_reserve_existence_reject_without_read(self):
  for rel in ('evidence/raw/confirmation.jsonl','evidence/sealed-reserve/reserve.jsonl'):
   with self.subTest(rel=rel),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve();mp,v,api,job,driver,runtime=self.fixture(root);f=root/rel;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b'NEVER OPEN')
    original=Path.read_bytes
    def guarded(path):
     if path==f:raise AssertionError('protected bytes read')
     return original(path)
    with patch.object(Path,'read_bytes',guarded),self.assertRaisesRegex(ValueError,'ALREADY_PRESENT'):p.preflight(root,mp,p.sha(mp),api)
 def test_invalid_model_and_mutation_during_replay_stop_before_copy(self):
  for kind in ('bad-model','replay-mutation'):
   with self.subTest(kind=kind),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve();mp,v,api,job,driver,runtime=self.fixture(root)
    if kind=='bad-model':
     model=json.loads((job.output/'model/frozen.json').read_bytes());model['selected_candidate']='UNKNOWN';model['model_sha256']=runtime.digest({k:x for k,x in model.items() if k!='model_sha256'});(job.output/'model/frozen.json').write_bytes(p.canonical(model));v['model_sha256']=model['model_sha256'];v['model_file_sha256']=p.sha(job.output/'model/frozen.json');gm=json.loads((job.output/'generation-manifest.json').read_bytes());gm['files']['model/frozen.json']=v['model_file_sha256'];gm['model_sha256']=v['model_sha256'];(job.output/'generation-manifest.json').write_bytes(p.canonical(gm));v['generation_manifest_sha256']=p.sha(job.output/'generation-manifest.json');mp.write_bytes(p.canonical(v))
    else:
     original=job.replay
     def mutated():
      report=original();(root/'evidence/raw/discovery.jsonl').write_bytes(b'changed');return report
     job.replay=mutated
    with patch.object(p,'load_driver',return_value=driver),patch.dict(sys.modules,{'models':runtime}),self.assertRaises(ValueError):p.promote(root,mp,p.sha(mp),root,api)
    self.assertFalse((root/'evidence/models/frozen.json').exists())
 def test_weight_source_plan_identity_and_replay_failure_rejected(self):
  for kind in ('weight','source','plan','replay'):
   with self.subTest(kind=kind),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve();mp,v,api,job,driver,runtime=self.fixture(root)
    if kind=='weight':job.value['weight_policy_sha256']='changed'
    elif kind=='source':job.value['source_closure_sha256']='changed'
    elif kind=='plan':(root/'config/preinvoke-catalog.json').write_bytes(b'changed')
    else:job.replay=lambda:{'status':'REPLAY_FAILED'}
    with patch.object(p,'load_driver',return_value=driver),patch.dict(sys.modules,{'models':runtime}),self.assertRaises(ValueError):p.promote(root,mp,p.sha(mp),root,api)
    self.assertFalse((root/'evidence/models/frozen.json').exists())
 def test_legacy_namespace_keeps_original_freeze_path(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();candidate=load('legacy_promotion_campaign',HERE/'campaign.candidate.py');commands=[]
   with patch.object(candidate,'require_gate',return_value={}),patch.object(candidate,'export_block',return_value=None),patch.object(candidate,'subprocess_checked',side_effect=lambda argv,*a:commands.append(argv)):
    result=candidate.dispatch(types.SimpleNamespace(command='freeze'),root,{},root/'action')
   self.assertEqual(len(commands),1);self.assertEqual(commands[0][1:3],['python/models.py','freeze']);self.assertIn(root/'evidence/models/frozen.json',result['artifact_paths'])
if __name__=='__main__':unittest.main()
