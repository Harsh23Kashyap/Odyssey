#!/usr/bin/env python3
"""Hash-bound V15 local issuer template; never performs AWS or runtime work.

Inspection and disposable validation are read-only. Issuance is a separate
explicit operation requiring a review receipt bound to all hashes and fresh
validation. It preserves prior canonical bytes and rolls back on rejection.
"""
from __future__ import annotations
import argparse, fcntl, hashlib, json, os, shutil, sys, tempfile, time, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
CANONICAL = ROOT / 'evidence/qualification/telemetry-allocation-x86.json'
FREEZE = ROOT / 'evidence/source/freeze.json'
BUILD = ROOT / 'evidence/build/manifest.json'
SIDECAR = ROOT / 'python/archive_auditor_binding.json'
QUAL = 'evidence/qualification/telemetry-allocation-x86.json'
HISTORY = ROOT / 'evidence/qualification/history'


def sha_bytes(raw: bytes) -> str: return hashlib.sha256(raw).hexdigest()
def sha(path: Path) -> str:
    if path.is_symlink() or not path.is_file(): raise ValueError('MISSING_OR_SYMLINK:' + str(path))
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024), b''): h.update(b)
    return h.hexdigest()
def jload(path: Path) -> dict:
    if path.is_symlink() or not path.is_file(): raise ValueError('MISSING_OR_SYMLINK_JSON:' + str(path))
    v=json.loads(path.read_bytes())
    if not isinstance(v,dict): raise ValueError('JSON_OBJECT_REQUIRED:' + str(path))
    return v
def jbytes(v) -> bytes: return (json.dumps(v,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def relfile(root: Path, rel: str) -> Path:
    p=Path(rel)
    if p.is_absolute() or '..' in p.parts or not p.parts: raise ValueError('UNSAFE_EVIDENCE_PATH:'+str(rel))
    q=root
    for part in p.parts:
        q=q/part
        if q.is_symlink(): raise ValueError('SYMLINK_EVIDENCE_PATH:'+str(rel))
    if not q.is_file() or not q.resolve().is_relative_to(root.resolve()): raise ValueError('MISSING_OR_ESCAPING_EVIDENCE:'+str(rel))
    return q

_PLAN_REF = None

def configure_plan(candidate):
    global _PLAN_REF
    reference=candidate.get('preparation',{}).get('epoch_plan_ref',{})
    path=relfile(ROOT,reference.get('path',''))
    if path.stat().st_size!=reference.get('bytes') or sha(path)!=reference.get('sha256'):
        raise ValueError('EPOCH_PLAN_REFERENCE_CHANGED')
    _PLAN_REF=reference

def validate_candidate(candidate_path: Path) -> dict:
    candidate_path=candidate_path if candidate_path.is_absolute() else ROOT/candidate_path
    if candidate_path.is_symlink() or not candidate_path.is_file() or not candidate_path.resolve().is_relative_to(ROOT):
        raise ValueError('CANDIDATE_PATH_INVALID')
    c=jload(candidate_path); configure_plan(c); old=jload(CANONICAL); oldraw=CANONICAL.read_bytes(); oldsha=sha_bytes(oldraw)
    issuer_sha=sha(Path(__file__))
    if c.get('preparation',{}).get('epoch_contract_sha256')!=sha(HERE/'renewal_contract.py'):
        raise ValueError('EPOCH_RENEWAL_CONTRACT_SOURCE_CHANGED')
    if oldsha != 'c8069a53147310424afa50ccd5422716cbd0374d0ee4628b813a0a7f3a176398' or len(old.get('evidence', [])) != 1613:
        raise ValueError('V15_PRIOR_CANONICAL_PRECONDITION_CHANGED')
    preparer=HERE/'prepare_epoch_renewal.py'
    if c.get('preparation',{}).get('epoch_renewal_preparer_sha256') != sha(preparer):
        raise ValueError('V15_PREPARER_SOURCE_HASH_MISMATCH')
    if c.get('review_script_sha256')!=issuer_sha or c.get('preparation',{}).get('issuer_sha256')!=issuer_sha:
        raise ValueError('CANDIDATE_ISSUER_SOURCE_HASH_MISMATCH')
    if (c.get('candidate_only') is not True or c.get('outcome')!='PASS'
        or c.get('qualification_stage')!='LOCAL_PINNED_X86_READINESS'
        or c.get('main_campaign_admitted') is not False
        or c.get('canonical_receipt_precondition_sha256')!=oldsha
        or sha(CANONICAL)!=oldsha): raise ValueError('CANDIDATE_OR_CANONICAL_PRECONDITION_INVALID')
    oldrows=old.get('evidence'); rows=c.get('evidence')
    if not isinstance(oldrows,list) or not isinstance(rows,list) or rows[:len(oldrows)]!=oldrows:
        raise ValueError('PRIOR_EVIDENCE_ROWS_NOT_PRESERVED')
    added=rows[len(oldrows):]
    if len(added)!=6: raise ValueError('EXPECTED_SIX_V15_EVIDENCE_ADDITIONS')
    seen=set()
    for r in added:
        if not isinstance(r,dict) or set(r)!={'path','bytes','sha256'} or r['path'] in seen: raise ValueError('EVIDENCE_ADDITION_SCHEMA_OR_DUPLICATE')
        seen.add(r['path']); p=relfile(ROOT,r['path'])
        if type(r['bytes']) is not int or p.stat().st_size!=r['bytes'] or sha(p)!=r['sha256']:
            raise ValueError('EVIDENCE_ADDITION_IDENTITY_MISMATCH:'+r['path'])
    freeze_sha=sha(FREEZE); build_sha=sha(BUILD); sidecar_sha=sha(SIDECAR)
    if c.get('source_freeze_sha256')!=freeze_sha or c.get('build_manifest_sha256')!=build_sha:
        raise ValueError('CANDIDATE_CURRENT_FREEZE_BUILD_MISMATCH')
    ctx=c.get('controller_context_rebind',{}); prior=old.get('controller_context_rebind',{})
    if (ctx.get('status')!='PREPARED_NOT_APPLIED' or ctx.get('previous_context_rebind')!=prior
        or ctx.get('prior_canonical_context_preserved') is not True or ctx.get('fresh_runtime_qualification_claimed') is not False
        or ctx.get('main_campaign_admitted') is not False): raise ValueError('V14_REBIND_CHAIN_NOT_PRESERVED')
    pctx=c.get('prior_canonical_context',{})
    if (pctx.get('controller_context_rebind')!=prior
        or pctx.get('previous_prior_canonical_context')!=old.get('prior_canonical_context')
        or pctx.get('canonical_sha256')!=oldsha or pctx.get('history_sha256')!=oldsha):
        raise ValueError('PRIOR_CANONICAL_CONTEXT_CHAIN_INVALID')
    hist=relfile(ROOT,pctx.get('history_path',''))
    if hist.read_bytes()!=oldraw: raise ValueError('PRIOR_CANONICAL_HISTORY_BYTES_MISMATCH')
    proof=relfile(ROOT,ctx.get('proof_path',''))
    if sha(proof)!=ctx.get('proof_sha256'): raise ValueError('V15_PROOF_HASH_MISMATCH')
    proof_obj=jload(proof)
    if (proof_obj.get('original_qualification',{}).get('sha256') != oldsha
        or proof_obj.get('original_qualification',{}).get('bytes') != len(oldraw)):
        raise ValueError('V15_PROOF_PRIOR_CANONICAL_BINDING_MISMATCH')
    for key,live in [('sidecar',SIDECAR),('current_source_freeze',FREEZE),('current_build_manifest',BUILD)]:
        ref=proof_obj.get(key,{})
        if ref.get('sha256') != sha(live) or ref.get('bytes') != live.stat().st_size:
            raise ValueError('V15_PROOF_SNAPSHOT_NOT_CURRENT:'+key)
    sidecar=jload(SIDECAR)
    compatibility_path=sidecar.get('compatibility',{}).get('receipt_path')
    compatibility=relfile(ROOT,compatibility_path)
    compatibility_sha=sha(compatibility)
    if (sidecar.get('status') != 'REVIEWED_ENABLED'
        or sidecar.get('compatibility',{}).get('receipt_sha256') != compatibility_sha
        or proof_obj.get('compatibility_receipt',{}).get('sha256') != compatibility_sha
        or proof_obj.get('generation_bridge',{}).get('compatibility_receipt_path') != compatibility_path
        or proof_obj.get('generation_bridge',{}).get('compatibility_receipt_sha256') != compatibility_sha):
        raise ValueError('V15_LIVE_COMPATIBILITY_BINDING_MISMATCH')
    ledger=relfile(ROOT,'evidence/raw/readiness.jsonl')
    if proof_obj.get('readiness_ledger',{}).get('sha256') != sha(ledger):
        raise ValueError('V15_READINESS_LEDGER_CHANGED')
    refs=[proof_obj.get(k) for k in ('compatibility_receipt','sidecar','current_source_freeze','current_build_manifest','prior_generation_index')]
    expected={(r.get('path'),r.get('bytes'),r.get('sha256')) for r in refs if isinstance(r,dict)}
    expected.add((ctx.get('proof_path'),proof.stat().st_size,sha(proof)))
    actual={(r['path'],r['bytes'],r['sha256']) for r in added}
    if len(expected)!=6 or actual!=expected: raise ValueError('V15_PROOF_EVIDENCE_ROW_BINDING_MISMATCH')
    if (proof_obj.get('status')!='LOCAL_IDENTICAL_RUNTIME_CONTROLLER_CONTEXT_REBIND_PROOF'
        or proof_obj.get('fresh_runtime_qualification_claimed') is not False
        or proof_obj.get('deployment_changed') is not False or proof_obj.get('aws_calls')!=0):
        raise ValueError('V15_PROOF_SCOPE_INVALID')
    ids=ctx.get('accepted_readiness_attempt_ids')
    if not isinstance(ids,list) or len(ids)!=40 or len(set(ids))!=40: raise ValueError('V15_ACCEPTED_SET_INVALID')
    if (ids != sorted(ids)
        or ids != proof_obj.get('readiness_ledger',{}).get('accepted_attempt_ids')
        or ids != proof_obj.get('generation_bridge',{}).get('compatibility_validation',{}).get('accepted_readiness_attempt_ids')
        or ids != jload(compatibility).get('accepted_readiness_attempt_ids')):
        raise ValueError('V15_ACCEPTED_SET_BINDING_MISMATCH')
    import importlib.util
    preparer_spec=importlib.util.spec_from_file_location('v15_bound_preparer',preparer)
    preparer_module=importlib.util.module_from_spec(preparer_spec)
    preparer_spec.loader.exec_module(preparer_module)
    preparer_module.configure_plan(_PLAN_REF['path'],_PLAN_REF['sha256'])
    preparer_module.verify_promotion_inputs(require_promoted=True)
    preparer_module.contract().verify_effective_delta(ROOT,preparer_module.plan(),proof_obj['generation_bridge']['compatibility_validation'])
    preparer_module._verify_accepted_ledger(ids)
    oldids=prior.get('accepted_readiness_attempt_ids')
    if not isinstance(oldids,list) or len(oldids)!=40 or not set(oldids).issubset(ids): raise ValueError('V14_ACCEPTED_SET_NOT_PRESERVED')
    return {'candidate':c,'candidate_path':str(candidate_path.resolve().relative_to(ROOT)),
            'candidate_sha256':sha(candidate_path),'candidate_bytes':candidate_path.stat().st_size,
            'canonical_precondition_sha256':oldsha,'prior_evidence_rows':len(oldrows),
            'added_evidence_rows':len(added),'total_evidence_rows':len(rows),
            'source_freeze_sha256':freeze_sha,'build_manifest_sha256':build_sha,
            'sidecar_sha256':sidecar_sha,'proof_sha256':sha(proof),
            'compatibility_sha256':compatibility_sha,
            'accepted_readiness_count':40,'previous_accepted_readiness_count':40,
            'fresh_runtime_qualification_claimed':False,'main_campaign_admitted':False}

def load_production_campaign():
    import importlib.util
    spec=importlib.util.spec_from_file_location("v15_origin_guard",HERE/"prepare_epoch_renewal.py")
    origin=importlib.util.module_from_spec(spec); spec.loader.exec_module(origin)
    origin.configure_plan(_PLAN_REF['path'],_PLAN_REF['sha256'])
    origin.load_active_production_modules()
    import campaign
    return campaign


def disposable_validate(v: dict) -> dict:
    """Run the production two allocation validators against an isolated root."""
    sys.path.insert(0,str(ROOT/'python'))
    campaign = load_production_campaign()
    c=v['candidate']; build=jload(BUILD); config=jload(ROOT/'config/campaign.json')
    allocation=jload(ROOT/'config/telemetry-allocation-contract-v2.json')
    with tempfile.TemporaryDirectory(prefix='lambda-v15-disposable-') as td:
        d=Path(td)
        def cp(src:Path, rel:str):
            dst=d/rel; dst.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(src,dst)
            if sha(dst)!=sha(src): raise ValueError('DISPOSABLE_COPY_HASH_MISMATCH:'+rel)
        cp(ROOT/'config/campaign.json','config/campaign.json')
        cp(ROOT/'config/telemetry-allocation-contract-v2.json','config/telemetry-allocation-contract-v2.json')
        cp(ROOT/'config/telemetry-memory-pool-v1.json','config/telemetry-memory-pool-v1.json')
        cp(FREEZE,'evidence/source/freeze.json'); cp(BUILD,'evidence/build/manifest.json')
        cp(ROOT/QUAL,QUAL)  # current qualification is replaced only inside temp root
        q=d/QUAL; q.write_bytes(jbytes(c))
        for key,legacy in [('worker_package_path','worker.zip'),('telemetry_layer_path','telemetry-layer.zip')]:
            rel=build.get(key) or 'evidence/build/'+legacy
            src=relfile(ROOT,rel); cp(src,rel)
        result=campaign.telemetry_resource_contract(config,d)
        campaign.require_telemetry_allocation_qualification(d,allocation)
    return {'status':'PASS','validators':['campaign.telemetry_resource_contract','campaign.require_telemetry_allocation_qualification'],
            'scope':'DISPOSABLE_TEMP_ROOT_ONLY','candidate_sha256':v['candidate_sha256'],
            'canonical_modified':False,'aws_calls':0,'reserve_access':False}

def review_template(v:dict, disposable:dict) -> dict:
    return {'status':'PENDING_ROOT_REVIEW','action':'ISSUE_CANONICAL_LOCAL_QUALIFICATION',
      'reviewer':'','candidate_path':v['candidate_path'],'candidate_sha256':v['candidate_sha256'],
      'canonical_precondition_sha256':v['canonical_precondition_sha256'],
      'issuer_source_sha256':sha(Path(__file__)), 'source_freeze_sha256':v['source_freeze_sha256'],
      'build_manifest_sha256':v['build_manifest_sha256'],'sidecar_sha256':v['sidecar_sha256'],
      'compatibility_sha256':v['compatibility_sha256'],'bridge_proof_sha256':v['proof_sha256'],
      'preserved_evidence_rows':v['prior_evidence_rows'],'added_evidence_rows':v['added_evidence_rows'],
      'total_evidence_rows':v['total_evidence_rows'],'accepted_readiness_count':40,
      'disposable_validation':disposable,'normal_campaign_qualification_guard':'PASSED_IN_DISPOSABLE_VIEW',
      'fresh_runtime_qualification_claimed':False,'main_campaign_admitted':False,
      'allow_atomic_canonical_write':True,'allow_rollback_on_validator_rejection':True}

def verify_review(path:Path, expected_sha:str, v:dict, disp:dict) -> dict:
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(ROOT.resolve()) or sha(path)!=expected_sha: raise ValueError('REVIEW_RECEIPT_MISSING_OR_HASH_MISMATCH')
    r=jload(path); expected=review_template(v,disp); expected['status']='APPROVED'
    if any(r.get(k)!=val for k,val in expected.items() if k!='reviewer') or not isinstance(r.get('reviewer'),str) or not r['reviewer'].strip():
        raise ValueError('REVIEW_SCOPE_MISMATCH')
    if r.get('status')!='APPROVED': raise ValueError('ROOT_REVIEW_NOT_APPROVED')
    return r

def issue(candidate_path:Path, review_path:Path, review_sha:str, action_dir:Path) -> dict:
    lockpath=ROOT/'evidence/locks/campaign.lock'; lockpath.parent.mkdir(parents=True,exist_ok=True)
    with lockpath.open('a+') as lock:
        try: fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as e: raise RuntimeError('ANOTHER_CAMPAIGN_OPERATION_IS_ACTIVE') from e
        v=validate_candidate(candidate_path); disp=disposable_validate(v); verify_review(review_path,review_sha,v,disp)
        action_dir=action_dir if action_dir.is_absolute() else ROOT/action_dir
        if action_dir.exists() or action_dir.is_symlink() or not action_dir.resolve().is_relative_to(ROOT): raise ValueError('ACTION_DIR_MUST_BE_NEW_AND_INSIDE_ROOT')
        action_dir.mkdir(parents=True,exist_ok=False)
        raw=CANONICAL.read_bytes(); oldsha=sha_bytes(raw)
        if oldsha!=v['canonical_precondition_sha256']: raise ValueError('CANONICAL_PRECONDITION_CHANGED')
        hist=HISTORY/f'telemetry-allocation-x86.json.{oldsha}.json'; HISTORY.mkdir(parents=True,exist_ok=True)
        if hist.exists():
            if hist.is_symlink() or hist.read_bytes()!=raw: raise ValueError('HISTORY_CONTENT_CONFLICT')
        else:
            with hist.open('xb') as f: f.write(raw); f.flush(); os.fsync(f.fileno())
            os.chmod(hist,0o444)
        payload=dict(v['candidate']); payload['candidate_only']=False
        payload['controller_context_rebind']=dict(payload['controller_context_rebind'])
        payload['controller_context_rebind'].update({'status':'CANONICAL_LOCAL_QUALIFICATION_REBOUND',
          'fresh_runtime_qualification_claimed':False,'main_campaign_admitted':False})
        payload['root_review']={'candidate_receipt_reviewed':True,'status':'CANONICAL_ISSUANCE_APPROVED','reviewer':jload(review_path)['reviewer'],
          'review_receipt_path':str(review_path.resolve().relative_to(ROOT)),'review_receipt_sha256':review_sha,
          'normal_campaign_qualification_guard':'PASSED_IN_DISPOSABLE_VIEW','promotion_authorized':True}
        payload['canonical_issuance']={'status':'ISSUED_AFTER_ROOT_REVIEW','canonical_precondition_sha256':oldsha,
          'history_path':str(hist.relative_to(ROOT)),'history_sha256':oldsha,'candidate_sha256':v['candidate_sha256'],
          'review_receipt_path':str(review_path.resolve().relative_to(ROOT)),'review_receipt_sha256':review_sha,
          'issuer_source_sha256':sha(Path(__file__)),'fresh_runtime_qualification_claimed':False,'main_campaign_admitted':False,'issued_utc_ns':time.time_ns()}
        proposed=jbytes(payload); (action_dir/'issuance-started.json').write_bytes(jbytes({'status':'READY_TO_REPLACE_AFTER_REVIEW','candidate_sha256':v['candidate_sha256'],'precondition_sha256':oldsha,'proposed_sha256':sha_bytes(proposed)}))
        tmp=CANONICAL.with_name(CANONICAL.name+'.v15tmp-'+uuid.uuid4().hex)
        with tmp.open('xb') as f: f.write(proposed); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,CANONICAL)
        directory_fd=os.open(str(CANONICAL.parent),os.O_RDONLY)
        try: os.fsync(directory_fd)
        finally: os.close(directory_fd)
        try:
            cfg=jload(ROOT/'config/campaign.json'); alloc=jload(ROOT/'config/telemetry-allocation-contract-v2.json')
            campaign = load_production_campaign()
            campaign.telemetry_resource_contract(cfg,ROOT); campaign.require_telemetry_allocation_qualification(ROOT,alloc)
        except BaseException as e:
            rollback=CANONICAL.with_name(CANONICAL.name+'.v15rollback-'+uuid.uuid4().hex)
            with rollback.open('xb') as f: f.write(raw); f.flush(); os.fsync(f.fileno())
            os.replace(rollback,CANONICAL)
            directory_fd=os.open(str(CANONICAL.parent),os.O_RDONLY)
            try: os.fsync(directory_fd)
            finally: os.close(directory_fd)
            if sha(CANONICAL)!=oldsha: raise RuntimeError('CANONICAL_ROLLBACK_FAILED') from e
            receipt={'status':'ROLLED_BACK_AFTER_VALIDATOR_REJECTION','canonical_sha256_restored':oldsha,'candidate_sha256':v['candidate_sha256'],'error_type':type(e).__name__,'error':str(e)[:1024],'aws_calls':0}
            (action_dir/'rollback-receipt.json').write_bytes(jbytes(receipt)); return receipt
        result={'status':'CANONICAL_LOCAL_QUALIFICATION_ISSUED','canonical_sha256':sha(CANONICAL),'history_sha256':sha(hist),'candidate_sha256':v['candidate_sha256'],'review_sha256':review_sha,'fresh_runtime_qualification_claimed':False,'main_campaign_admitted':False,'aws_calls':0}
        (action_dir/'issuance-complete.json').write_bytes(jbytes(result)); return result

def main():
    p=argparse.ArgumentParser(); p.add_argument('--candidate',required=True); p.add_argument('--inspect',action='store_true'); p.add_argument('--validate-disposable',action='store_true'); p.add_argument('--write-review-template'); p.add_argument('--issue',nargs=3,metavar=('REVIEW','REVIEW_SHA256','ACTION_DIR')); a=p.parse_args()
    v=validate_candidate(Path(a.candidate))
    if a.issue:
        review,review_sha,action=a.issue; print(json.dumps(issue(Path(a.candidate),Path(review),review_sha,Path(action)),sort_keys=True)); return
    if a.inspect: print(json.dumps(v,sort_keys=True)); return
    if a.validate_disposable or a.write_review_template:
        d=disposable_validate(v)
        if a.write_review_template:
            out=Path(a.write_review_template); out=out if out.is_absolute() else ROOT/out
            if out.exists() or out.is_symlink() or not out.resolve().is_relative_to(ROOT): raise ValueError('REVIEW_TEMPLATE_OUTPUT_INVALID')
            out.parent.mkdir(parents=True,exist_ok=True); out.write_bytes(jbytes(review_template(v,d)))
            print(json.dumps({'status':'DISPOSABLE_VALIDATION_PASS_REVIEW_TEMPLATE_PENDING','review_template':str(out.relative_to(ROOT)),'review_sha256':sha(out),'candidate_sha256':v['candidate_sha256']},sort_keys=True)); return
        print(json.dumps(d,sort_keys=True)); return
    p.error('select --inspect, --validate-disposable, --write-review-template, or --issue')
if __name__=='__main__': main()
