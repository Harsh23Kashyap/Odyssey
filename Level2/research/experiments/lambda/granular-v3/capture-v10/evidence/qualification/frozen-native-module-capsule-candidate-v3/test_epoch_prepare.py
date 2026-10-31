"""Whole staged native functions inside capsule, synthetic static-admission seam."""
import contextlib,hashlib,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
H=Path(__file__).resolve().parent;ROOT=H.parents[2];sys.path.insert(0,str(H))
from capsule import Capsule,authority
from operation_native_lease import NativeLease,_KEY
sys.path.insert(0,str(ROOT/'python'));from actions import campaign_lock
spec=importlib.util.spec_from_file_location('epoch_fixture_cases',ROOT/'evidence/qualification/epoch-static-dynamic-split-candidate-v1/test_split.py');cases=importlib.util.module_from_spec(spec);spec.loader.exec_module(cases)
STAGED=H/'fixture-source/python'
def encoded(v):return(json.dumps(v,sort_keys=True,separators=(',',':'))+'\n').encode()
class EpochPreparation(unittest.TestCase):
 @contextlib.contextmanager
 def fixture(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();old=cases.Split();a,config,order,index,records,legacy,full,ctx,previous,module=old.fixture(root);initial=full();manifest=dict(ctx.manifest,generation=index['generation']);mr={'path':'snapshot/epoch.json','bytes':len(encoded(manifest)),'sha256':hashlib.sha256(encoded(manifest)).hexdigest()};a.static[mr['path']]=encoded(manifest);a.static['python/calibration_epoch_runtime_binding.json']=encoded({'reference_map':[{'original':ref,'snapshot':ref}for ref in [*ctx.manifest.values(),mr]],'original_epoch_manifest_ref':mr});a.static['python/calibration_epoch_binding.json']=encoded({'previous_generation_index_ref':previous});refs={};objects=root/'objects';objects.mkdir()
   rawfreeze=(ROOT/'evidence/source/freeze.json').read_bytes();self.assertEqual(hashlib.sha256(rawfreeze).hexdigest(),'c21aaa1358968f7fb157b80b29542f6ea0eba583986fa99032870df3710e464d');baseline={r['path']:r for r in json.loads(rawfreeze)['artifacts']}
   names=('controller','actions','archive','qualification','operations','budget_policy','calibration_epoch_admission','calibration_epoch_runtime','calibration_epoch_reference_map','deployment_generation','epoch_static','epoch_dynamic','auditor_operation_static','campaign')
   for name in names:
    rel='python/'+name+'.py'
    if (STAGED/(name+'.py')).is_file():raw=(STAGED/(name+'.py')).read_bytes()
    else:
     row=baseline[rel];raw=(ROOT/row['archived_path']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),row['sha256']);self.assertEqual(len(raw),row['bytes'])
    a.static[rel]=raw
   for name,raw in a.static.items():
    digest=hashlib.sha256(raw).hexdigest();(objects/digest).write_bytes(raw);logical=dict(path=name,bytes=len(raw),sha256=digest);refs[name]=(logical,dict(logical,path='objects/'+digest))
   dynamic={'config/campaign.json','evidence/orders/calibration.json','evidence/raw/calibration.jsonl',str((root/'evidence/deployment/generations'/index['generation']['source_freeze_sha256']/index['generation']['build_manifest_sha256']/'index.json').relative_to(root))}
   manager=campaign_lock(root)
   with manager:
    proof=dict(initial=initial,immutable=refs,dynamic=dynamic,request_prefix='evidence/attempts/calibration/',modules={});token=authority.Activation(authority._KEY,root,'calibration',5,manager,NativeLease(_KEY,root,manager),proof);authority._LIVE[id(token)]=token
    try:yield Capsule(token).prepare(('controller','calibration_epoch_admission','calibration_epoch_runtime','deployment_generation','epoch_dynamic','epoch_static','auditor_operation_static','campaign')),root,config,order,index,records,old
    finally:token._active=False;authority._LIVE.pop(id(token),None)
 def test_actual_staged_prepare_seals_and_consumes_once(self):
  with self.fixture()as(c,root,*rest):
   h=c.call_epoch_prepare(root);payload=json.loads(c.a.load_static(h));self.assertEqual(payload['root'],str(root));self.assertEqual(payload['binding']['charged_attempt_ids'],['historic']);self.assertIsNone(c.a._initial)
   with self.assertRaisesRegex(ValueError,'ALREADY_CONSUMED'):c.call_epoch_prepare(root)
 def test_actual_staged_projection_fresh_append_and_fatal(self):
  with self.fixture()as(c,root,config,order,index,records,old):
   h=c.call_epoch_prepare(root);before=c.project_epoch(root,h);self.assertEqual(before['charged'],['historic']);old.append(root,config,order,index,records,0);after=c.project_epoch(root,h);self.assertEqual(after['current'],['synth-0']);self.assertEqual(len(after['charged']),2);self.assertIsNone(c.a._initial)
   d=records[-2];(root/d['request_path']).write_bytes(b'{}')
   with self.assertRaises(ValueError):c.project_epoch(root,h)
 def test_actual_admit_deployment_guard_and_native_budget_not_skipped(self):
  with self.fixture()as(c,root,config,order,index,records,old):
   h=c.call_epoch_prepare(root);cell=order[1];deployment=next(f for f in index['functions']if f['memory_mb']==cell['memory_mb'])
   with self.assertRaisesRegex(ValueError,'DEPLOYMENT_CHANGED'):c.admit_epoch(root,config,cell,dict(deployment,version='2'),h)
   # Synthetic static fixture intentionally lacks full campaign budget policy.
   # Exact native budget function runs and refuses, rather than a green seam.
   with self.assertRaisesRegex(KeyError,'attempt_ceiling'):c.admit_epoch(root,config,cell,deployment,h)
   self.assertEqual(c.a._used,2)
 def test_direct_loaded_function_without_boundary_refuses(self):
  with self.fixture()as(c,root,*rest):
   with self.assertRaisesRegex(ValueError,'BOUNDARY_REQUIRED'):c.modules['epoch_static'].prepare_epoch_static(root,c.a)
 def test_actual_campaign_dispatch_entry_routes_then_refuses_unprovided_gate_reads(self):
  with self.fixture()as(c,root,config,*rest):
   c.a._capsule=c
   with self.assertRaisesRegex(ValueError,'UNDECLARED_IO'):
    c.a.dispatch_calibration(config,c.a.limit,root/'evidence/actions'/('a'*32))
   with self.assertRaisesRegex(ValueError,'DISPATCH_LIMIT'):c.a.dispatch_calibration(config,50,root/'evidence/actions'/('a'*32))
if __name__=='__main__':unittest.main()
