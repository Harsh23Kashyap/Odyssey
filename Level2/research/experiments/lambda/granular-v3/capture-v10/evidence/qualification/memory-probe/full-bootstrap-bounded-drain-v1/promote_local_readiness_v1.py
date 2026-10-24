"""Promote the root-reviewed finite local readiness decision, preserving history."""
import hashlib,json,os,sys
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[4]
BASE=Path(__file__).resolve().parent
OLD='488b44b57c3c2148e37662eb61a5e242407ec7cf03add54a10fd86380e0dc596'
CANDIDATE='891d64eff48d525bca8adc8c8aca5fa72c08fa0e1d73915872305e3cd340678f'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def main():
 sys.path.insert(0,str(ROOT/'python'))
 from campaign import gate_is_current,require_telemetry_allocation_qualification
 candidate=BASE/'local-readiness-candidate-v1.json'
 canonical=ROOT/'evidence/qualification/telemetry-allocation-x86.json'
 history=ROOT/'evidence/qualification/history'/f'telemetry-allocation-x86.json.{OLD}.json'
 receipt=BASE/'local-readiness-promotion-v1.json'
 if receipt.exists():raise RuntimeError('PROMOTION_ALREADY_RECORDED')
 if sha(candidate)!=CANDIDATE or sha(canonical)!=OLD or sha(history)!=OLD:raise RuntimeError('REVIEWED_RECEIPT_BYTES_CHANGED')
 if not gate_is_current(ROOT,'build'):raise RuntimeError('BUILD_GATE_NOT_CURRENT')
 d=json.loads(candidate.read_text())
 refs=[];seen=set()
 for ref in d['evidence']:
  p=Path(ref['path']);p=p if p.is_absolute() else ROOT/p
  if p.is_symlink() or not p.is_file() or p.stat().st_size!=ref['bytes'] or sha(p)!=ref['sha256']:raise RuntimeError('EVIDENCE_REFERENCE_INVALID:'+str(p))
  if p==canonical:ref={**ref,'path':str(history.relative_to(ROOT))}
  identity=(ref['path'],ref['sha256'])
  if identity not in seen:refs.append(ref);seen.add(identity)
 refs.append({'path':str(candidate.relative_to(ROOT)),'bytes':candidate.stat().st_size,'sha256':CANDIDATE})
 d['evidence']=refs
 d['created_utc']=datetime.now(timezone.utc).isoformat()
 d['decision']='Root accepts the exact current build for LOCAL_PINNED_X86_READINESS under the approved additive 16 MiB scoped worker telemetry heap plus 40 MiB helper address-space envelope. Current source ownership, real worker Q3/Q9 traces, protocol/fault cases and simultaneous pressure evidence jointly support this finite decision. This does not establish a physical RSS cap, full-cap saturation, AWS behavior, or main-campaign admission.'
 d['root_review']={'candidate_sha256':CANDIDATE,'original_receipt_sha256':OLD,'method':'All candidate evidence references rehashed before promotion; old canonical reference redirected to immutable history rather than a self-reference.'}
 payload=(json.dumps(d,indent=2,sort_keys=True)+'\n').encode()
 preserved=BASE/'local-readiness-approved-v1.json'
 with preserved.open('xb') as f:f.write(payload);f.flush();os.fsync(f.fileno())
 temporary=canonical.with_name('telemetry-allocation-x86.pending-local-v1.json')
 with temporary.open('xb') as f:f.write(payload);f.flush();os.fsync(f.fileno())
 os.replace(temporary,canonical)
 try:
  contract=json.loads((ROOT/'config/telemetry-allocation-contract-v2.json').read_text())
  require_telemetry_allocation_qualification(ROOT,contract)
  if not gate_is_current(ROOT,'build'):raise RuntimeError('BUILD_GATE_CHANGED')
 except BaseException:
  rollback=canonical.with_name('telemetry-allocation-x86.rollback-local-v1.json')
  with rollback.open('xb') as f:f.write(history.read_bytes());f.flush();os.fsync(f.fileno())
  os.replace(rollback,canonical)
  raise
 result={'status':'LOCAL_PINNED_X86_READINESS_ACCEPTED_NOT_MAIN_ADMISSION','canonical_sha256':sha(canonical),'approved_receipt_path':str(preserved.relative_to(ROOT)),'historical_receipt_sha256':OLD,'candidate_sha256':CANDIDATE,'evidence_count':len(refs),'main_campaign_admitted':False,'created_utc':datetime.now(timezone.utc).isoformat()}
 with receipt.open('x') as f:json.dump(result,f,indent=2);f.write('\n')
 print(json.dumps(result,sort_keys=True))
if __name__=='__main__':main()
