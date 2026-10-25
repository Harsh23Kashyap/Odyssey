#!/usr/bin/env python3
"""Read-only integrity and outcome audit for an unqualified allocator diagnostic archive."""
from __future__ import annotations
import argparse, hashlib, json, re, tarfile
from pathlib import Path, PurePosixPath
ROOT=Path(__file__).resolve().parents[4]
HELPER_EXE='/opt/granular-telemetry/telemetry-extension'
def sha_bytes(b:bytes)->str:return hashlib.sha256(b).hexdigest()
def sha_file(p:Path)->str:return sha_bytes(p.read_bytes())
def readj(p:Path)->dict:
    if p.is_symlink() or not p.is_file():raise ValueError(f'expected regular file: {p}')
    x=json.loads(p.read_text())
    if not isinstance(x,dict):raise ValueError(f'expected JSON object: {p}')
    return x
def member_json(payload,name):
    raw=payload.get(name)
    if raw is None:raise ValueError('archive member missing: '+name)
    v=json.loads(raw)
    if not isinstance(v,dict):raise ValueError('archive JSON must be object: '+name)
    return v
def archive_payload(p:Path,expected_sha:str,expected_bytes:int):
    if p.is_symlink() or p.stat().st_size!=expected_bytes or sha_file(p)!=expected_sha:raise ValueError('archive does not match sidecar bytes/hash')
    payload={}
    with tarfile.open(p,'r:gz') as archive:
        members=archive.getmembers()
        if len(members)>20000:raise ValueError('archive member cap exceeded')
        for m in members:
            name=m.name
            while name.startswith('./'):name=name[2:]
            q=PurePosixPath(name)
            if not name or q.is_absolute() or '..' in q.parts or name in payload:raise ValueError('unsafe/duplicate archive member')
            if m.isdir():continue
            if not m.isfile():raise ValueError('non-regular archive member')
            f=archive.extractfile(m)
            if f is None:raise ValueError('unreadable archive member')
            payload[name]=f.read()
    inventory=payload.get('artifact-hashes.tsv')
    if inventory is None:raise ValueError('archive lacks artifact-hashes.tsv')
    listed={}
    for line in inventory.decode().splitlines():
        digest,absolute=line.split('  ',1)
        if not re.fullmatch(r'[0-9a-f]{64}',digest) or '/results/' not in absolute:raise ValueError('malformed archive inventory')
        rel=absolute.rsplit('/results/',1)[1]
        if rel in listed or rel=='artifact-hashes.tsv':raise ValueError('duplicate/self-referential inventory row')
        listed[rel]=digest
    actual=set(payload)-{'artifact-hashes.tsv'}
    if actual!=set(listed) or any(sha_bytes(payload[k])!=v for k,v in listed.items()):raise ValueError('archive internal artifact hashes mismatch')
    return payload,{'archive_sha256':expected_sha,'archive_bytes':expected_bytes,'member_count':len(payload),'inventory_rows':len(listed),'inventory_hashes_match':True}
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--archive',type=Path,required=True);ap.add_argument('--archive-receipt',type=Path,required=True)
    ap.add_argument('--preparation-receipt',type=Path,required=True);ap.add_argument('--candidate-manifest',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True);args=ap.parse_args()
    if args.output.exists() or args.output.is_symlink():raise SystemExit('OUTPUT_MUST_BE_NEW')
    side=readj(args.archive_receipt);prep=readj(args.preparation_receipt);manifest=readj(args.candidate_manifest)
    payload,archive_info=archive_payload(args.archive,side.get('archive_sha256'),side.get('archive_bytes'))
    report=member_json(payload,'pressure-overlap/report.json')
    sim=report.get('simultaneous_pressure_overlap') or {}
    diag=manifest.get('diagnostic_helper') or {}
    rows={r['path']:r for r in manifest.get('files',[]) if isinstance(r,dict) and isinstance(r.get('path'),str)}
    helper_row=rows.get('binaries/telemetry-extension') or {}
    checks={}
    checks['sidecar_success_and_candidate_binding']=(side.get('status')=='RESULTS_ARCHIVED' and side.get('guest_exit_code')==0 and side.get('candidate_id')==manifest.get('candidate_id') and side.get('classification')=='NOT_CANONICAL_NOT_ADMISSION' and side.get('admission_eligible') is False)
    checks['preparation_candidate_binding']=(prep.get('status')=='PREPARED_NOT_LAUNCHED' and prep.get('candidate_id')==manifest.get('candidate_id') and prep.get('candidate_manifest_sha256')==sha_file(args.candidate_manifest) and prep.get('vm_launched') is False and prep.get('docker_started') is False)
    checks['diagnostic_role_and_expected_pad']=(diag.get('classification')=='UNQUALIFIED_LOCAL_ALLOCATOR_STACK_DIAGNOSTIC_ONLY' and diag.get('binary_sha256')==helper_row.get('sha256') and diag.get('vm_pad_bytes') in (0,1048576))
    checks['archive_manifest_and_prep_copies_exact']=(payload.get('candidate-manifest.json')==args.candidate_manifest.read_bytes() and payload.get('preparation-receipt.json')==args.preparation_receipt.read_bytes())
    checks['fixture_completed_without_error']=(report.get('complete') is True and report.get('error') is None and report.get('qualification_state')=='UNQUALIFIED_FOR_COMBINED_64_MIB' and report.get('extension_exit_code')==0 and report.get('probe_exit_code')==0 and payload.get('full-truststore-v1-container-exit-code.txt',b'').strip()==b'0')
    checks['same_process_pressure_overlap_passed']=(sim.get('verified') is True and sim.get('helper_pid',0)>0 and sim.get('worker_pid',0)>0 and sim.get('s3_response_hold_ns',0)>=400_000_000 and len(sim.get('helper_vm_samples_during_held_put',[]))>0)
    checks['helper_limits_and_allocator_no_denial']=(report.get('helper_launcher_rlimit',{}).get('effective_bytes')==40*1024*1024 and report.get('helper_launcher_rlimit',{}).get('hard_bytes')==40*1024*1024 and all(s.get('cap_bytes')==32505856 and s.get('denied_allocations')==0 for s in report.get('helper_allocator_snapshots',[]) if isinstance(s,dict)) and len(report.get('helper_allocator_snapshots',[]))>=2)
    stderr=payload.get('pressure-overlap/extension.stderr.log',b'')
    checks['diagnostic_startup_and_no_allocation_failure_capture']=(b'ALLOC_DIAG_WARMUP complete' in stderr and b'ALLOC_DIAGNOSTIC_VM_PAD requested_bytes='+str(diag.get('vm_pad_bytes','')).encode() in stderr and b'ALLOC_DIAGNOSTIC status=' not in stderr and b'ALLOC_DIAGNOSTIC_PCS' not in stderr and b'ALLOC_DIAGNOSTIC_MAPS_BEGIN' not in stderr and b'GRANULAR_TELEMETRY_RUST_ALLOCATOR boundary=shutdown' in stderr)
    # The report identity is in the container PID namespace; sampler NSpid starts
    # at the guest host PID and ends at the container PID. Join both namespaces.
    overlap_identity=sim.get('helper_target_identity') or {}
    samples=[]
    for line in payload.get('helper-process-samples.jsonl',b'').decode().splitlines():
        try:r=json.loads(line)
        except json.JSONDecodeError:continue
        h=r.get('helper')
        if isinstance(h,dict) and h.get('nspid'):
            ns=[int(v) for v in h['nspid'].split() if v.isdigit()]
            if ns and ns[-1]==overlap_identity.get('namespace_pid'): samples.append((h,ns))
    joined=[(h,ns) for h,ns in samples if h.get('start_ticks')==overlap_identity.get('start_ticks') and h.get('exe')==HELPER_EXE and h.get('exe_sha256')==helper_row.get('sha256') and h.get('exe_sha256_matches_expected') is True and h.get('exe_hash_bytes')==helper_row.get('bytes') and h.get('status_values',{}).get('VmSize','').split()[:1] and int(h['status_values']['VmSize'].split()[0])<=40960]
    checks['sampler_process_join_across_pid_namespaces']=(bool(joined) and all(ns[0]==h.get('pid') and h.get('pid')>0 and h.get('start_ticks')==overlap_identity.get('start_ticks') for h,ns in joined))
    map_ok=False
    if joined:
        map_ok=True; map_count=0
        for h,ns in joined:
            snap=h.get('maps_snapshot')
            if not isinstance(snap,dict):continue
            map_count+=1
            name=snap.get('path');body=payload.get('helper-maps/'+str(name))
            if (not isinstance(name,str) or body is None or len(body)!=snap.get('bytes') or snap.get('truncated') is not False or HELPER_EXE.encode() not in body):map_ok=False;break
    checks['bounded_helper_maps_match_samples']=map_ok and bool(joined) and map_count>0
    checks['raw_and_normalized_s3_fixture_artifacts_present']=('pressure-overlap/uploaded-objects/object-0012.body' in payload and 'pressure-overlap/uploaded-objects/object-0013.body' in payload)
    outcome='PAD0_DIAGNOSTIC_ARCHIVE_AUDITED_NO_ALLOCATOR_FAILURE' if diag.get('vm_pad_bytes')==0 and all(checks.values()) else ('PAD1M_DIAGNOSTIC_ARCHIVE_AUDITED' if diag.get('vm_pad_bytes')==1048576 and all(checks.values()) else 'DIAGNOSTIC_ARCHIVE_AUDIT_INCOMPLETE_OR_FAILED')
    result={'schema_version':1,'status':outcome,'classification':'UNQUALIFIED_LOCAL_DIAGNOSTIC_ONLY','admission_eligible':False,'qualification_claim':False,'checks':checks,'passed_checks':sum(checks.values()),'check_count':len(checks),'all_checks_passed':all(checks.values()),'candidate_manifest_sha256':sha_file(args.candidate_manifest),'preparation_receipt_sha256':sha_file(args.preparation_receipt),'archive_receipt_sha256':sha_file(args.archive_receipt),'archive':archive_info,'helper':{'sha256':helper_row.get('sha256'),'bytes':helper_row.get('bytes'),'diagnostic_vm_pad_bytes':diag.get('vm_pad_bytes'),'helper_samples_with_pid_namespace_join':len(joined),'max_joined_vmsize_kib':max([int(h['status_values']['VmSize'].split()[0]) for h,_ in joined],default=None),'allocator_snapshots':report.get('helper_allocator_snapshots'),'extension_stderr_sha256':sha_bytes(stderr),'extension_stderr_bytes':len(stderr)},'scope':'bounded offline archive and process evidence audit; not combined 64 MiB qualification, AWS deployment evidence, or readiness/admission'}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x') as f:json.dump(result,f,indent=2,sort_keys=True);f.write('\n')
    print(json.dumps({'status':outcome,'passed_checks':result['passed_checks'],'check_count':result['check_count'],'failed_checks':[k for k,v in checks.items() if not v],'output':str(args.output)},sort_keys=True))
    return 0 if all(checks.values()) else 1
if __name__=='__main__':raise SystemExit(main())
