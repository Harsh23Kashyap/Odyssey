"""Read-only projected exact-delta/native-map test. Review fixture exists only in temp root."""
import ast,hashlib,importlib.util,json,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];H=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python'))
def module(n,p):
 s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
a=module('calibration_epoch_admission',H/'calibration_epoch_admission.py');sys.modules['calibration_epoch_admission']=a
m=module('projected_archive_auditor',H/'archive_auditor_session.py');builder=module('projected_contract_builder',H/'prepare_contract.py')
from archive import source_paths
from actions import digest
from controller import _source_map_from_freeze
policy=json.loads((ROOT/'python/archive_auditor_binding.json').read_bytes());compat=policy['compatibility'];receipt=json.loads((ROOT/compat['receipt_path']).read_bytes())
prior=receipt['previous_deployment_generation'];before,_=_source_map_from_freeze(ROOT,ROOT/prior['source_freeze_path'],previous=True)
paths=source_paths(ROOT);after={str(p.relative_to(ROOT)):digest(p) for p in paths if str(p.relative_to(ROOT))!='python/archive_auditor_binding.json'}
for name in ('controller.py','archive_auditor_session.py','calibration_epoch_admission.py'):after['python/'+name]=digest(H/name)
contract=builder.candidate(ROOT)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def put(root,name,value):
 raw=builder.raw_json(value);p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw);return {'path':name,'bytes':len(raw),'sha256':sha(raw)}
with tempfile.TemporaryDirectory() as d:
 isolated=Path(d);(isolated/'python').mkdir();(isolated/'config').mkdir()
 (isolated/'python/calibration_epoch_binding.json').write_bytes((ROOT/'python/calibration_epoch_binding.json').read_bytes())
 if (ROOT/'config/build-toolchain.json').exists():(isolated/'config/build-toolchain.json').write_bytes((ROOT/'config/build-toolchain.json').read_bytes())
 contract_ref=put(isolated,'python/calibration_epoch_auditor_contract.json',contract)
 review=put(isolated,'evidence/qualification/calibration-epoch-auditor-contract-v1/fixture-review.json',{'status':'BOUNDED_GO_FOR_CALIBRATION_EPOCH_AUDITOR_SOURCE_COMPATIBILITY_NOT_CLOUD_ADMISSION','source_contract_ref':contract_ref,'scope':'ISOLATED_TEST_FIXTURE_NOT_ACTUAL_APPROVAL'})
 pointer=put(isolated,'python/calibration_epoch_auditor_review.json',{'review_ref':review})
 for r in (contract_ref,review,pointer):after[r['path']]=r['sha256']
 # Execute the actual installed classifier function against isolated metadata;
 # all source hashes in before/after were read from actual archive/candidate bytes.
 import campaign
 native_predicate=campaign.requires_worker_rebuild
 old_worker={p:h for p,h in before.items() if native_predicate(ROOT,ROOT/p)}
 proposed_worker={p:h for p,h in after.items() if native_predicate(isolated,isolated/p)}
 if old_worker!=proposed_worker:raise ValueError('PROJECTED_NATIVE_WORKER_MAP_CHANGED')
 previous=dict(compat['previous_worker_identity']);current=dict(compat['current_worker_identity'])
 current.update(source_freeze_sha256='0'*64,build_manifest_sha256='1'*64)
 result=m.validate_worker_compatibility(receipt,previous=previous,current=current,
  worker_inputs_previous=old_worker,worker_inputs_current=proposed_worker,
  source_paths_previous=before,source_paths_current=after,policy_sidecar_path='python/archive_auditor_binding.json',epoch_root=isolated)
 unknown=dict(after,**{'python/unreviewed.py':'2'*64})
 try:m.validate_worker_compatibility(receipt,previous=previous,current=current,worker_inputs_previous=old_worker,worker_inputs_current=proposed_worker,source_paths_previous=before,source_paths_current=unknown,policy_sidecar_path='python/archive_auditor_binding.json',epoch_root=isolated)
 except m.SessionAuditError as e:
  if 'EPOCH_SOURCE_DELTA_MISMATCH' not in str(e):raise
 else:raise ValueError('UNREVIEWED_DELTA_ACCEPTED')
 print(json.dumps({'status':'PROJECTED_ACTUAL_BYTES_EXACT_DELTA_AND_NATIVE_INPUT_MAP_PASS','native_worker_files':len(old_worker),
  'original_declared_delta':len(result['controller_only_changed_paths']),'effective_changed_paths':len(result['effective_controller_only_changed_paths']),
  'historical_refs':result['calibration_epoch_source_contract']['historical_source_refs'],'unknown_delta_rejected':True,
  'review_fixture_only':True,'active_changes':False,'cloud_admission':False},sort_keys=True))
