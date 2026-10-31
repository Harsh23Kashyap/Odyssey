"""Unactivated epoch split. Production requires separately reviewed opaque authority."""
import hashlib,json
from pathlib import Path
from epoch_dynamic import native_subset,view_from_native_identity
ORIGINAL_NATIVE={'path':'evidence/qualification/calibration-epoch-controller-candidate-v3/original-controller.py','sha256':'848ed0823887cc01799d8091b61b404d24ac5d997205b966bd12d3025a4af912'}
def need(ok,msg):
 if not ok:raise ValueError(msg)
def encoded(x):return(json.dumps(x,sort_keys=True,separators=(',',':'))+'\n').encode()
def authority(root,activation):
 # No Boolean/digest/object protocol fallback: absent real module fails closed.
 from frozen_operation_authority import require_activation
 a=require_activation(activation);a.assert_operation(Path(root).resolve(),'calibration');return a
def generation_from_identity(root,identity):
 from deployment_generation import DeploymentGeneration
 return DeploymentGeneration(identity['source_freeze_sha256'],identity['build_manifest_sha256'],identity['worker_package_sha256'],identity['telemetry_layer_sha256'],identity['function_prefix'],Path(root).resolve()/'evidence/deployment/generations'/identity['source_freeze_sha256']/identity['build_manifest_sha256'])
def prepare_epoch_static(root,activation):
 a=authority(root,activation);root=Path(root).resolve()
 from controller import read_records,ledger_path
 from calibration_epoch_admission import load_admitted_epoch,policy
 from calibration_epoch_runtime import load_context
 from deployment_generation import load_generation_index
 config_raw=a.read_immutable({'path':'config/campaign.json'});order_raw=a.read_immutable({'path':'evidence/orders/calibration.json'});config=json.loads(config_raw);order=json.loads(order_raw)
 # Genuine old path retains every source/native map/ZIP/binding/equivalence/gate check.
 view=load_admitted_epoch(root,config,order,read_records(ledger_path(root,'calibration')))
 ctx=load_context(root);need(ctx is not None,'PINNED_RUNTIME_REQUIRED_FOR_SPLIT');manifest=ctx.manifest;generation=generation_from_identity(root,view.runtime_identity);index=load_generation_index(generation,config);p=policy(root)
 refs={'config_ref':ctx.mapped(manifest['config_ref']),'freeze_ref':ctx.mapped(manifest['source_freeze_ref']),'build_ref':ctx.mapped(manifest['build_manifest_ref'])}
 raw=a.read_immutable(ORIGINAL_NATIVE);native_subset(raw)
 definition=dict(config['blocks']['calibration']);definition['approved_cell_caps']={'Q3-sf1-m3072-n1':9}
 index_raw=a.read_dynamic(str((generation.directory/'index.json').relative_to(root)));need(json.loads(index_raw)==index,'INDEX_CHANGED_DURING_PREPARE')
 payload=dict(schema=1,root=str(root),config=config,order=order,config_sha256=hashlib.sha256(config_raw).hexdigest(),order_sha256=hashlib.sha256(order_raw).hexdigest(),index_sha256=hashlib.sha256(index_raw).hexdigest(),binding=view.binding,definition=definition,runtime_identity=view.runtime_identity,manifest_sha256=view.manifest_sha256,index=index,old_runtime=json.loads(a.read_immutable(p['previous_generation_index_ref'])),refs=refs,original_native_ref=ORIGINAL_NATIVE)
 # Do NOT retain view, records, current_ids, states, budgets or fatal results.
 for ref in refs.values():a.read_immutable(ref)
 return a.store_static(encoded(payload))
def generation_from_verified_static(root,activation,handle):
 a=authority(root,activation);payload=json.loads(a.load_static(handle));need(payload.get('schema')==1 and payload.get('root')==str(Path(root).resolve()),'STATIC_EPOCH_SCOPE');config_raw=a.read_dynamic('config/campaign.json');config=json.loads(config_raw);need(config==payload['config']and hashlib.sha256(config_raw).hexdigest()==payload['config_sha256'],'EPOCH_CONFIG_DRIFT');generation=generation_from_identity(root,payload['runtime_identity'])
 from deployment_generation import load_generation_index,generation_index_path
 index=load_generation_index(generation,config);index_raw=a.read_dynamic(str(generation_index_path(generation).relative_to(Path(root).resolve())));need(index==payload['index']and json.loads(index_raw)==index and hashlib.sha256(index_raw).hexdigest()==payload['index_sha256'],'EPOCH_INDEX_DRIFT');return generation,index

def project_epoch_records(root,activation,handle):
 a=authority(root,activation);root=Path(root).resolve();payload=json.loads(a.load_static(handle));generation,index=generation_from_verified_static(root,activation,handle)
 from controller import read_records,ledger_path,unexpected_recorder_failure,terminal_failure_requires_review,is_partial_audit_incomplete_outcome
 order_raw=a.read_dynamic('evidence/orders/calibration.json');order=json.loads(order_raw);need(order==payload['order']and hashlib.sha256(order_raw).hexdigest()==payload['order_sha256'],'EPOCH_ORDER_DRIFT');path=ledger_path(root,'calibration');raw=a.read_dynamic(str(path.relative_to(root)));records=read_records(path);need(encoded(records)==encoded([json.loads(x)for x in raw.splitlines()if x]),'LEDGER_CHANGED_DURING_PROJECTION')
 native=native_subset(a.read_immutable(payload['original_native_ref']))
 view=view_from_native_identity(payload['binding'],records,index,order,payload['definition'],native,old_runtime=payload['old_runtime'],new_runtime=index,root=root,static_reader=a.read_immutable,request_reader=a.read_dynamic,**payload['refs'])
 dispatches={r['attempt_id']:r for r in records if r['record_type']=='DISPATCH'}
 for row in records:
  if row.get('attempt_id')not in view.current_ids:continue
  need(unexpected_recorder_failure('calibration',row)is None,'CURRENT_RECORDER_PAUSE_REQUIRED')
  if row['record_type']=='OUTCOME'and(row.get('qualification',{}).get('qualification_errors')or(row.get('observation',{}).get('query_success')and row.get('qualification',{}).get('query_correct')is False)or terminal_failure_requires_review(row.get('observation',{})))and not is_partial_audit_incomplete_outcome(root,row,dispatches.get(row['attempt_id'])):
   raise RuntimeError('BLOCK_CONTAINS_IDENTITY_OR_CORRECTNESS_FAILURE; source/campaign must be reviewed before continuing')
 view.runtime_identity=payload['runtime_identity'];view.manifest_sha256=payload['manifest_sha256'];return view
