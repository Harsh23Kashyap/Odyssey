import hashlib,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
H=Path(__file__).resolve().parent;ROOT=H.parents[2];sys.path.insert(0,str(ROOT/'python'))
a=importlib.util.spec_from_file_location('calibration_epoch_admission',H/'calibration_epoch_admission.py');am=importlib.util.module_from_spec(a);a.loader.exec_module(am);sys.modules['calibration_epoch_admission']=am
s=importlib.util.spec_from_file_location('successor_auditor',H/'archive_auditor_session.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def h(raw):return hashlib.sha256(raw).hexdigest()
def store(root,path,value):
 raw=(json.dumps(value,sort_keys=True,indent=2)+'\n').encode();p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw);return {'path':path,'bytes':len(raw),'sha256':h(raw)}
class Contract(unittest.TestCase):
 def fixture(self,root):
  common={k:'a'*64 for k in ('worker_zip_sha256','bootstrap_sha256','helper_sha256','telemetry_layer_sha256','launcher_sha256','config_sha256','sql_sha256','data_sha256','plan_sha256','trace_schema_sha256')};common.update(runtime_identity='fixture',source_freeze_sha256='b'*64,build_manifest_sha256='c'*64)
  receipt=dict(common,kind='ARCHIVE_AUDITOR_CONTROLLER_ONLY_COMPATIBILITY',previous_generation_sha256='d'*64,current_generation_sha256='e'*64,previous_source_freeze_sha256='b'*64,current_source_freeze_sha256='b'*64,previous_build_manifest_sha256='c'*64,current_build_manifest_sha256='c'*64,controller_only_changed_paths=['python/controller.py'],accepted_readiness_attempt_ids=['fixture'],readiness_attempts_rerun=False,feature_generation_changed=False)
  historical=store(root,'evidence/qualification/historical.json',{'fixture':True})
  policy=store(root,'python/calibration_epoch_binding.json',{'schema_version':1,'block':'calibration','adapter_ref':{'path':'evidence/qualification/calibration-epoch-controller-candidate-v4/epoch_candidate.py','sha256':'e60ea10eec2ae14857a672ef918b2d42b53de09c3efa6309315234d28e1960b1'},'historical_source_refs':[historical],'previous_generation_index_ref':{'path':'evidence/deployment/generations/old/index.json'}})
  names={'python/archive.py','python/campaign.py','python/controller.py','python/platform_logs.py','python/archive_auditor_session.py','python/calibration_epoch_admission.py','python/calibration_epoch_platform.py'}
  managed={k:h(k.encode()) for k in names};managed['python/archive_auditor_session.py']=h((H/'archive_auditor_session.py').read_bytes())
  contract=store(root,'python/calibration_epoch_auditor_contract.json',{'schema_version':1,'kind':'CALIBRATION_EPOCH_FINITE_AUDITOR_SOURCE_CONTRACT','original_receipt_canonical_sha256':h(m.canonical_bytes(receipt)),'original_declared_delta':receipt['controller_only_changed_paths'],'static_epoch_policy_ref':policy,'managed_source_hashes':managed})
  review=store(root,'evidence/qualification/fixture-review.json',{'status':'BOUNDED_GO_FOR_CALIBRATION_EPOCH_AUDITOR_SOURCE_COMPATIBILITY_NOT_CLOUD_ADMISSION','source_contract_ref':contract})
  pointer=store(root,'python/calibration_epoch_auditor_review.json',{'review_ref':review})
  before={'python/controller.py':'0'*64,'src/native.rs':'f'*64};after=dict(before,**managed)
  for r in (historical,policy,contract,pointer,review):after[r['path']]=r['sha256']
  return dict(receipt=receipt,previous=common,current=common,worker_inputs_previous={'src/native.rs':'f'*64},worker_inputs_current={'src/native.rs':'f'*64},source_paths_previous=before,source_paths_current=after)
 def validate(self,args,root=None):
  kwargs=dict(args);receipt=kwargs.pop('receipt');return m.validate_worker_compatibility(receipt,**kwargs,epoch_root=root)
 def test_separate_reviewed_delta_preserves_original_receipt(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);args=self.fixture(root);original=m.canonical_bytes(args['receipt']);result=self.validate(args,root)
   self.assertEqual(m.canonical_bytes(args['receipt']),original)
   self.assertEqual(result['controller_only_changed_paths'],['python/controller.py']);self.assertGreater(len(result['effective_controller_only_changed_paths']),1)
   self.assertTrue(result['calibration_epoch_source_contract']['legacy_receipt_unchanged']);self.assertFalse(result['calibration_epoch_source_contract']['cloud_admission'])
 def test_legacy_validator_still_rejects_expansion(self):
  with tempfile.TemporaryDirectory() as d:
   args=self.fixture(Path(d))
   with self.assertRaisesRegex(m.SessionAuditError,'SOURCE_PATH_DELTA_MISMATCH'):self.validate(args)
 def test_unknown_path_and_native_drift_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);args=self.fixture(root);args['source_paths_current']['python/unreviewed.py']='1'*64
   with self.assertRaisesRegex(m.SessionAuditError,'EPOCH_SOURCE_DELTA'):self.validate(args,root)
   args['worker_inputs_current']['src/native.rs']='0'*64
   with self.assertRaisesRegex(m.SessionAuditError,'WORKER_INPUT_SET_CHANGED'):self.validate(args,root)
 def test_managed_and_historical_hash_tamper_rejected(self):
  for name,error in [('python/archive.py','MANAGED_SOURCE_BYTES_CHANGED'),('evidence/qualification/historical.json','HISTORICAL_SOURCE_MAP_CHANGED')]:
   with tempfile.TemporaryDirectory() as d:
    root=Path(d);args=self.fixture(root);args['source_paths_current'][name]='0'*64
    with self.assertRaisesRegex(m.SessionAuditError,error):self.validate(args,root)
if __name__=='__main__':unittest.main()
