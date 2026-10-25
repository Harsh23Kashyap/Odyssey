#!/usr/bin/env python3
"""Audit the expected diagnostic failure archive and symbolicated stack, not qualification."""
from __future__ import annotations
import argparse,hashlib,json,re,tarfile
from pathlib import Path,PurePosixPath
ROOT=Path(__file__).resolve().parents[4]
EXE='/opt/granular-telemetry/telemetry-extension'
def hb(b):return hashlib.sha256(b).hexdigest()
def hf(p):return hb(p.read_bytes())
def jfile(p):
 if p.is_symlink() or not p.is_file():raise ValueError('input is not a regular file: '+str(p))
 return json.loads(p.read_text())
def main():
 a=argparse.ArgumentParser(description=__doc__)
 for n in ('archive','archive-receipt','preparation-receipt','candidate-manifest','symbolication','output'):a.add_argument('--'+n,type=Path,required=True)
 x=a.parse_args()
 if x.output.exists() or x.output.is_symlink():raise SystemExit('OUTPUT_MUST_BE_NEW')
 side,prep,manifest,sym=(jfile(p) for p in (x.archive_receipt,x.preparation_receipt,x.candidate_manifest,x.symbolication))
 if x.archive.is_symlink() or hf(x.archive)!=side.get('archive_sha256') or x.archive.stat().st_size!=side.get('archive_bytes'):raise SystemExit('ARCHIVE_SIDECAR_MISMATCH')
 payload={}
 with tarfile.open(x.archive,'r:gz') as t:
  members=t.getmembers()
  if len(members)>20000:raise SystemExit('ARCHIVE_TOO_MANY_MEMBERS')
  for m in members:
   name=m.name
   while name.startswith('./'):name=name[2:]
   q=PurePosixPath(name)
   if not name or q.is_absolute() or '..' in q.parts or name in payload:raise SystemExit('UNSAFE_ARCHIVE_MEMBER')
   if m.isdir():continue
   if not m.isfile():raise SystemExit('NONREGULAR_ARCHIVE_MEMBER')
   f=t.extractfile(m)
   if f is None:raise SystemExit('UNREADABLE_ARCHIVE_MEMBER')
   payload[name]=f.read()
 inv=payload.get('artifact-hashes.tsv')
 if inv is None:raise SystemExit('MISSING_ARCHIVE_HASH_INVENTORY')
 rows={}
 for line in inv.decode().splitlines():
  digest,path=line.split('  ',1)
  if not re.fullmatch('[0-9a-f]{64}',digest) or '/results/' not in path:raise SystemExit('BAD_INVENTORY_ROW')
  rel=path.rsplit('/results/',1)[1]
  if rel in rows or rel=='artifact-hashes.tsv':raise SystemExit('DUPLICATE_INVENTORY_ROW')
  rows[rel]=digest
 if set(payload)-{'artifact-hashes.tsv'}!=set(rows) or any(hb(payload[k])!=v for k,v in rows.items()):raise SystemExit('ARCHIVE_INVENTORY_HASH_MISMATCH')
 report=json.loads(payload['pressure-overlap/report.json']);diag=manifest.get('diagnostic_helper',{});helper=next(r for r in manifest['files'] if r['path']=='binaries/telemetry-extension')
 stderr=payload['pressure-overlap/extension.stderr.log']; text=stderr.decode(errors='replace')
 mfail=re.search(r'GRANULAR_TELEMETRY_ALLOC_FAILURE kind=UNDERLYING_SYSTEM_FAILURE requested_bytes=(\d+) cap_bytes=(\d+) live_bytes=(\d+) high_water_bytes=(\d+) denied_allocations=(\d+) vm_size_available=(\d+) vm_size_bytes=(\d+)',text)
 mdiag=re.search(r'ALLOC_DIAGNOSTIC status=UNQUALIFIED_LOCAL_ONLY operation=(\w+) requested_bytes=(\d+) cap_bytes=(\d+) live_bytes=(\d+) high_water_bytes=(\d+) denied_allocations=(\d+) vm_size_available=(\d+) vm_size_bytes=(\d+) pid=(\d+)',text)
 frames=[f for f in sym.get('frames',[]) if isinstance(f,dict)]
 symbols=[s.get('symbol','') for f in frames for s in f.get('containing_symbols',[]) if isinstance(s,dict)]
 joined=[];pid=int(mdiag.group(9)) if mdiag else None
 for line in payload.get('helper-process-samples.jsonl',b'').decode().splitlines():
  try:row=json.loads(line)
  except json.JSONDecodeError:continue
  h=row.get('helper')
  if not isinstance(h,dict):continue
  ns=h.get('nspid','').split()
  if ns and ns[-1].isdigit() and int(ns[-1])==pid and h.get('exe')==EXE and h.get('exe_sha256')==helper['sha256'] and h.get('start_ticks'):
   joined.append((h,ns))
 maps_in_log=re.search(r'ALLOC_DIAGNOSTIC_MAPS_BEGIN\n(.*?)ALLOC_DIAGNOSTIC_MAPS_END',text,re.S)
 checks={
  'archive_sidecar_and_internal_inventory_valid':side.get('status')=='RESULTS_ARCHIVED_WITH_FAILURE' and side.get('guest_exit_code')==1 and side.get('candidate_id')==manifest.get('candidate_id') and side.get('archive_sha256')==hf(x.archive) and bool(rows),
  'preparation_and_manifest_hash_bound':prep.get('status')=='PREPARED_NOT_LAUNCHED' and prep.get('candidate_id')==manifest.get('candidate_id') and prep.get('candidate_manifest_sha256')==hf(x.candidate_manifest) and payload.get('candidate-manifest.json')==x.candidate_manifest.read_bytes() and payload.get('preparation-receipt.json')==x.preparation_receipt.read_bytes(),
  'diagnostic_pad_and_binary_identity':diag.get('classification')=='UNQUALIFIED_LOCAL_ALLOCATOR_STACK_DIAGNOSTIC_ONLY' and diag.get('vm_pad_bytes')==1048576 and diag.get('binary_sha256')==helper.get('sha256')==sym.get('binary_sha256') and sym.get('mapped_path')==EXE,
  'realloc_failure_under_caps_at_expected_vm_size':bool(mfail and mdiag and mdiag.group(1)=='realloc' and int(mfail.group(1))==131086 and int(mfail.group(2))==32505856 and int(mfail.group(5))==1 and int(mfail.group(6))==1 and int(mfail.group(7))==41771008 and int(mfail.group(7))<=41943040 and int(mdiag.group(8))==41771008),
  'fixed_buffer_backtrace_and_maps_captured':bool(mdiag and 'ALLOC_DIAGNOSTIC_PCS' in text and maps_in_log and EXE in maps_in_log.group(1) and 'ALLOC_DIAGNOSTIC_MAPS_TRUNCATED' not in text),
  'helper_samples_bind_same_container_pid_and_binary':bool(joined) and all(int(ns[0])==h.get('pid') and int(ns[-1])==pid and h.get('exe_sha256_matches_expected') is True and h.get('exe_hash_bytes')==helper['bytes'] for h,ns in joined),
  'symbolication_binds_log_and_resolves_aws_encoder':sym.get('status')=='OFFLINE_DIAGNOSTIC_SYMBOLICATION' and sym.get('log_sha256')==hb(stderr) and any('BytesMut::reserve_inner' in s for s in symbols) and any('unsigned_encoded_chunk' in s for s in symbols) and any('SdkBody::poll_next' in s for s in symbols),
  'fixture_failure_preserved_without_claiming_pass':report.get('complete') is False and report.get('qualification_state')=='UNQUALIFIED_FOR_COMBINED_64_MIB' and report.get('error')=='TimeoutError: helper did not begin the gated first chunk PUT' and payload.get('full-truststore-v1-container-exit-code.txt',b'').strip()==b'1',
 }
 result={'schema_version':1,'status':'PAD1M_DIAGNOSTIC_REALLOCATION_FAILURE_AND_STACK_AUDITED' if all(checks.values()) else 'PAD1M_DIAGNOSTIC_AUDIT_INCOMPLETE_OR_FAILED','classification':'UNQUALIFIED_LOCAL_DIAGNOSTIC_ONLY','qualification_claim':False,'admission_eligible':False,'checks':checks,'passed_checks':sum(checks.values()),'check_count':len(checks),'all_checks_passed':all(checks.values()),'archive_sha256':hf(x.archive),'archive_bytes':x.archive.stat().st_size,'archive_member_count':len(payload),'artifact_inventory_count':len(rows),'candidate_manifest_sha256':hf(x.candidate_manifest),'preparation_receipt_sha256':hf(x.preparation_receipt),'symbolication_sha256':hf(x.symbolication),'helper_stderr_sha256':hb(stderr),'helper_stderr_bytes':len(stderr),'failure':{'operation':mdiag.group(1) if mdiag else None,'requested_bytes':int(mdiag.group(2)) if mdiag else None,'live_bytes':int(mdiag.group(4)) if mdiag else None,'denied_allocations':int(mdiag.group(6)) if mdiag else None,'VmSize_bytes':int(mdiag.group(8)) if mdiag else None,'container_pid':pid,'matching_sampler_rows':len(joined),'symbol_names':symbols},'scope':'diagnostic failure archive audit only; not qualification, deployment evidence, or campaign admission'}
 x.output.parent.mkdir(parents=True,exist_ok=True)
 with x.output.open('x') as f:json.dump(result,f,indent=2,sort_keys=True);f.write('\n')
 print(json.dumps({'status':result['status'],'passed_checks':result['passed_checks'],'check_count':result['check_count'],'failed_checks':[k for k,v in checks.items() if not v],'output':str(x.output)},sort_keys=True))
 return 0 if all(checks.values()) else 1
if __name__=='__main__':raise SystemExit(main())
