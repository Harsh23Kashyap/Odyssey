#!/usr/bin/env python3
"""Root-review gated promoter for the local readiness receipt. Do not run early."""
import argparse, hashlib, json, os, tarfile
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[4]; BASE=Path(__file__).resolve().parent
CANONICAL=ROOT/'evidence/qualification/telemetry-allocation-x86.json'
HISTORY=ROOT/'evidence/qualification/history'
EXPECTED_FREEZE='4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0'
EXPECTED_MANIFEST='7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a'

def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()

def verify_ref(ref):
 p=Path(ref['path']);p=p if p.is_absolute() else ROOT/p
 if p.is_symlink() or not p.is_file() or p.stat().st_size!=ref['bytes'] or sha(p)!=ref['sha256']:raise RuntimeError('EVIDENCE_REFERENCE_INVALID:'+str(p))
 if 'archive_member' in ref:
  with tarfile.open(p,'r:gz') as tf:
   m=tf.getmember(ref['archive_member']); data=tf.extractfile(m).read()
  if len(data)!=ref['member_bytes'] or hashlib.sha256(data).hexdigest()!=ref['member_sha256']:raise RuntimeError('ARCHIVE_MEMBER_REFERENCE_INVALID:'+ref['archive_member'])
 return p

def main():
 ap=argparse.ArgumentParser()
 ap.add_argument('--candidate-sha256',required=True);ap.add_argument('--canonical-sha256',required=True)
 ap.add_argument('--root-review',action='store_true',help='assert independent root review of these exact candidate and canonical bytes')
 a=ap.parse_args()
 if not a.root_review:raise RuntimeError('ROOT_REVIEW_REQUIRED')
 cand=BASE/'local-readiness-candidate-v1.json';approved=BASE/'local-readiness-approved-v1.json';promotion=BASE/'local-readiness-promotion-v1.json'
 if approved.exists() or promotion.exists():raise RuntimeError('PROMOTION_ALREADY_RECORDED')
 if sha(cand)!=a.candidate_sha256:raise RuntimeError('CANDIDATE_BYTES_CHANGED')
 if CANONICAL.is_symlink() or not CANONICAL.is_file() or sha(CANONICAL)!=a.canonical_sha256:raise RuntimeError('CANONICAL_PRECONDITION_CHANGED')
 original=CANONICAL.read_bytes()
 if hashlib.sha256(original).hexdigest()!=a.canonical_sha256:raise RuntimeError('CANONICAL_HASH_CHANGED_BEFORE_WRITE')
 d=json.loads(cand.read_text())
 if (d.get('qualification_stage')!='LOCAL_PINNED_X86_READINESS' or d.get('outcome')!='PASS' or d.get('main_campaign_admitted') is not False or d.get('source_freeze_sha256')!=EXPECTED_FREEZE or d.get('build_manifest_sha256')!=EXPECTED_MANIFEST):raise RuntimeError('CANDIDATE_SCHEMA_OR_IDENTITY_INVALID')
 refs=[];seen=set()
 for ref in d.get('evidence',[]):
  p=verify_ref(ref)
  if p==CANONICAL:
   if ref['sha256']!=a.canonical_sha256:raise RuntimeError('CANONICAL_REFERENCE_MISMATCH')
   ref={**ref,'path':str((HISTORY/f'telemetry-allocation-x86.json.{a.canonical_sha256}.json').relative_to(ROOT))}
  key=(ref['path'],ref['sha256'],ref.get('archive_member'))
  if key not in seen:refs.append(ref);seen.add(key)
 if not refs:raise RuntimeError('EMPTY_EVIDENCE_LIST')
 # Preserve the active canonical bytes under their content hash before replacing.
 HISTORY.mkdir(exist_ok=True)
 hist=HISTORY/f'telemetry-allocation-x86.json.{a.canonical_sha256}.json'
 try:fd=os.open(hist,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 except FileExistsError:
  if hist.read_bytes()!=original:raise RuntimeError('HASH_HISTORY_COLLISION')
 else:
  with os.fdopen(fd,'wb') as f:f.write(original);f.flush();os.fsync(f.fileno())
 if sha(hist)!=a.canonical_sha256:raise RuntimeError('HASH_HISTORY_VERIFY_FAILED')
 d['evidence']=refs
 d['created_utc']=datetime.now(timezone.utc).isoformat()
 d['decision']='Root accepts the exact current build for LOCAL_PINNED_X86_READINESS under the finite additive 16 MiB worker telemetry heap plus 40 MiB helper address-space envelope. Evidence is local component evidence only; it establishes neither a physical RSS cap, full 64 MiB saturation, AWS qualification, nor main-campaign admission.'
 d['root_review']={'candidate_sha256':a.candidate_sha256,'original_receipt_sha256':a.canonical_sha256,'method':'Rehashed candidate evidence, preserved active canonical bytes by hash, then validated the replaced canonical receipt against the current build gate.'}
 payload=(json.dumps(d,indent=2,sort_keys=True)+'\n').encode()
 # Preserve an independently reviewable approved copy before canonical replacement.
 with approved.open('xb') as f:f.write(payload);f.flush();os.fsync(f.fileno())
 temp=CANONICAL.with_name(CANONICAL.name+'.pending-local-readiness')
 with temp.open('xb') as f:f.write(payload);f.flush();os.fsync(f.fileno())
 os.replace(temp,CANONICAL)
 try:
  import sys;sys.path.insert(0,str(ROOT/'python'))
  from campaign import gate_is_current, require_telemetry_allocation_qualification
  contract=json.loads((ROOT/'config/telemetry-allocation-contract-v2.json').read_text())
  require_telemetry_allocation_qualification(ROOT,contract)
  if not gate_is_current(ROOT,'build'):raise RuntimeError('BUILD_GATE_CHANGED')
 except BaseException:
  rollback=CANONICAL.with_name(CANONICAL.name+'.rollback-local-readiness')
  with rollback.open('xb') as f:f.write(original);f.flush();os.fsync(f.fileno())
  os.replace(rollback,CANONICAL)
  raise
 result={'status':'LOCAL_PINNED_X86_READINESS_ACCEPTED_NOT_MAIN_ADMISSION','canonical_sha256':sha(CANONICAL),'approved_receipt_path':str(approved.relative_to(ROOT)),'historical_receipt_sha256':a.canonical_sha256,'candidate_sha256':a.candidate_sha256,'evidence_count':len(refs),'main_campaign_admitted':False,'created_utc':datetime.now(timezone.utc).isoformat()}
 with promotion.open('x') as f:json.dump(result,f,indent=2);f.write('\n')
 print(json.dumps(result,sort_keys=True))
if __name__=='__main__':main()
