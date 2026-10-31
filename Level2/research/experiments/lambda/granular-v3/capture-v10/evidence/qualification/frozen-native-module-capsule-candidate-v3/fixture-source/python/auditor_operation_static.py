"""Unactivated auditor static facts; no session/SDK/counter state is cached."""
import hashlib,json
from pathlib import Path
def need(ok,msg):
 if not ok:raise ValueError(msg)
def encoded(value):return(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()
def authority(root,activation,entry):
 from frozen_operation_authority import require_activation
 a=require_activation(activation);a.assert_operation(Path(root).resolve(),'calibration');a.assert_capsule_entry(__name__,entry);return a
def prepare_auditor_static(root,config,activation):
 a=authority(root,activation,'prepare_auditor_static');root=Path(root).resolve()
 import controller as c
 from deployment_generation import generation_index_path,load_generation_index
 config_raw=a.read_immutable({'path':'config/campaign.json'});policy=c.load_archive_auditor_policy(root)
 if policy is None:return a.store_static(encoded({'schema':1,'root':str(root),'policy':None,'config':config,'config_raw_sha256':sha(config_raw)}))
 from archive_auditor_session import validate_auditor_binding
 binding=validate_auditor_binding(policy['binding']);policy_raw=a.read_immutable({'path':c.ARCHIVE_AUDITOR_POLICY_PATH});need(json.loads(policy_raw)==policy,'AUDITOR_POLICY_SOURCE_JOIN')
 compat=policy['compatibility'];receipt_ref={'path':compat['receipt_path'],'sha256':compat['receipt_sha256']};receipt_raw=a.read_immutable(receipt_ref);receipt=json.loads(receipt_raw);need(sha(receipt_raw)==compat['receipt_sha256'],'AUDITOR_RECEIPT_SOURCE_JOIN')
 worker=c.build_artifact_path(root,'worker_package_path','worker.zip');layer=None if c.platform_capture_mode(config)in ('cloudwatch_only','telemetry_api_internal')else c.build_artifact_path(root,'telemetry_layer_path','telemetry-layer.zip')
 generation,bridge=c.resolve_controller_generation(root,config,worker,layer);need(bridge is not None,'ARCHIVE_AUDITOR_COMPATIBILITY_BRIDGE_MISSING')
 order_raw=a.read_immutable({'path':'evidence/orders/readiness.json'});order=json.loads(order_raw);ledger_path=c.ledger_path(root,'readiness');ledger_raw=a.read_dynamic(str(ledger_path.relative_to(root)));rows=c.read_records(ledger_path);need(rows==[json.loads(x)for x in ledger_raw.splitlines()if x],'AUDITOR_READINESS_CHANGED_DURING_PREPARE');cohort=c.deployment_generation_cohort(root,config,'readiness',order,rows,require_restart_review=True);need(cohort is not None,'AUDITOR_READINESS_COHORT_NOT_REPRODUCIBLE')
 ids=set(cohort['current_attempt_ids']or[]);accepted=sorted(row['attempt_id']for row in rows if row.get('record_type')=='OUTCOME'and row.get('attempt_id')in ids and row.get('qualification',{}).get('benchmark_eligible')is True);seed=receipt.get('accepted_readiness_attempt_ids');need(isinstance(seed,list)and seed and seed==sorted(set(seed))and set(seed)<=set(accepted),'AUDITOR_READINESS_SEED_ATTEMPT_INVALID')
 index=load_generation_index(generation,config);index_path=str(generation_index_path(generation).relative_to(root));index_raw=a.read_dynamic(index_path);need(json.loads(index_raw)==index,'AUDITOR_INDEX_CHANGED_DURING_PREPARE')
 payload={'schema':1,'root':str(root),'config':config,'config_document':json.loads(config_raw),'config_raw_sha256':sha(config_raw),'policy':policy,'policy_raw_sha256':sha(policy_raw),'receipt_ref':dict(receipt_ref,bytes=len(receipt_raw)),'binding':binding,'compatibility':bridge['compatibility_validation'],'generation':index['generation'],'index':index,'index_path':index_path,'index_sha256':sha(index_raw),'readiness_order_sha256':sha(order_raw),'readiness_ledger_path':str(ledger_path.relative_to(root)),'readiness_ledger_sha256':sha(ledger_raw),'readiness_cohort_identity':cohort['identity'],'current_accepted':accepted}
 # Seal only fixed configuration/provenance/readiness checkpoint, NEVER session/job counts.
 return a.store_static(encoded(payload))
def load_auditor_static(root,config,activation,handle):
 a=authority(root,activation,'load_auditor_static');root=Path(root).resolve();p=json.loads(a.load_static(handle));need(p.get('schema')==1 and p.get('root')==str(root)and p.get('config')==config,'AUDITOR_STATIC_SCOPE')
 raw=a.read_dynamic('config/campaign.json');need(sha(raw)==p['config_raw_sha256'],'AUDITOR_CONFIG_DRIFT')
 if p['policy']is None:return p
 need(json.loads(raw)==p['config_document'],'AUDITOR_CONFIG_DRIFT');need(sha(a.read_immutable({'path':'python/archive_auditor_binding.json'}))==p['policy_raw_sha256'],'AUDITOR_POLICY_DRIFT');need(sha(a.read_immutable(p['receipt_ref']))==p['receipt_ref']['sha256'],'AUDITOR_RECEIPT_DRIFT')
 need(sha(a.read_dynamic('evidence/orders/readiness.json'))==p['readiness_order_sha256']and sha(a.read_dynamic(p['readiness_ledger_path']))==p['readiness_ledger_sha256'],'AUDITOR_READINESS_DRIFT')
 from deployment_generation import DeploymentGeneration,validate_generation_index
 g=p['generation'];generation=DeploymentGeneration(g['source_freeze_sha256'],g['build_manifest_sha256'],g['worker_package_sha256'],g['telemetry_layer_sha256'],g['function_prefix'],root/Path(p['index_path']).parent)
 index_raw=a.read_dynamic(p['index_path']);index=json.loads(index_raw);validate_generation_index(index,generation,config);need(sha(index_raw)==p['index_sha256']and index==p['index'],'AUDITOR_INDEX_DRIFT')
 return p
