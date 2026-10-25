#!/usr/bin/env python3
"""Prepare isolated pad-0 and pad-1MiB no-NIC diagnostic pressure candidates.

Stages candidates and guarded QEMU launch recipes only. Never starts QEMU,
Docker, the helper, the allocation fixture, or a cloud invocation.
"""
from __future__ import annotations
import hashlib, json, os, shutil, subprocess
from pathlib import Path, PurePosixPath
ROOT=Path(__file__).resolve().parents[4]
HERE=Path(__file__).resolve().parent
PRESSURE=ROOT/'evidence/qualification/platform-group-allocation-v1/full-pressure'
BASE=PRESSURE/'candidate-run002'
BASE_SHA='a87cd682a1528ceb30bee618b6974485f0788c8425f1bf5465987a642f1a4120'
BUILD=HERE/'build-receipt-v1.json'
HELPER=HERE/'build-output/lambda/telemetry-allocator-diagnostic/bootstrap'
HOST_GUARD=ROOT/'evidence/qualification/memory-probe/full-system-x86-v1/vm_guard.py'
PARENT=ROOT/'evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2'
SEAL=ROOT/'evidence/qualification/memory-probe/full-bootstrap-x86-v3/supplemental-derived-parent-seal-v1.json'
PARENT_GUARD=ROOT/'evidence/qualification/memory-probe/full-system-x86-v1/run-003/host-guard-offline.json'
PREPARER=ROOT/'evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/full-truststore-v1/prepare_full_truststore_run001.py'
BASE_HELPER='5a6c9f40a8ae6466e74f60515051fe88843dde3ae4acede1b5072a269f6332b2'
EXPECTED_LAUNCHER='13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb'
def sha(p:Path)->str:return hashlib.sha256(p.read_bytes()).hexdigest()
def ident(p:Path)->dict:return {'path':str(p.relative_to(ROOT)),'bytes':p.stat().st_size,'sha256':sha(p)}
def readj(p:Path)->dict:
    if p.is_symlink() or not p.is_file(): raise ValueError(f'not a regular JSON file: {p}')
    return json.loads(p.read_text())
def safe_replace_bytes(p:Path,data:bytes)->None:
    temp=p.with_name(p.name+'.new')
    if temp.exists() or temp.is_symlink(): raise ValueError(f'temporary path exists: {temp}')
    with temp.open('xb') as f: f.write(data); f.flush(); os.fsync(f.fileno())
    os.replace(temp,p)
def clone_hardlink(src:Path,dst:Path)->None:
    def link(a,b):
        if os.path.islink(a): raise ValueError(f'symlink in source tree: {a}')
        os.link(a,b)
    shutil.copytree(src,dst,copy_function=link)
def verify_manifest(root:Path,m:dict)->None:
    seen=set()
    for row in m.get('files',[]):
        rel=row.get('path') if isinstance(row,dict) else None
        q=PurePosixPath(rel) if isinstance(rel,str) else None
        if not q or not rel or q.is_absolute() or '..' in q.parts or rel in seen: raise ValueError(f'unsafe manifest path {rel!r}')
        seen.add(rel); p=root/Path(*q.parts)
        if p.is_symlink() or not p.is_file() or p.stat().st_size!=row.get('bytes') or sha(p)!=row.get('sha256'): raise ValueError(f'candidate row mismatch {rel}')
def stage_variant(pad:int,label:str)->dict:
    candidate=PRESSURE/f'diagnostic-candidate-{label}'; work=PRESSURE/f'diagnostic-{label}-work'; output=PRESSURE/f'diagnostic-{label}-output'
    if any(p.exists() or p.is_symlink() for p in (candidate,work,output)): raise ValueError(f'variant destination already exists: {label}')
    clone_hardlink(BASE,candidate)
    m=readj(candidate/'candidate-manifest.json')
    if m.get('candidate_id')!='current-platform-group-full-pressure-v2' or m.get('classification')!='NOT_CANONICAL_NOT_ADMISSION' or m.get('admission_eligible') is not False: raise ValueError('base candidate identity/classification mismatch')
    verify_manifest(BASE,m)
    old_row=next((r for r in m['files'] if r['path']=='binaries/telemetry-extension'),None)
    if not old_row or old_row['sha256']!=BASE_HELPER: raise ValueError('baseline helper is not expected canonical helper')
    if readj(BUILD).get('binary',{}).get('sha256')!=sha(HELPER): raise ValueError('diagnostic build receipt does not bind helper')
    if sha(candidate/'binaries/telemetry-limit-launcher')!=EXPECTED_LAUNCHER: raise ValueError('launcher identity mismatch')
    staged_helper=candidate/'binaries/telemetry-extension'; tmp=staged_helper.with_name('telemetry-extension.diagnostic.new')
    shutil.copyfile(HELPER,tmp); os.chmod(tmp,0o755); os.replace(tmp,staged_helper)
    diag_dir=candidate/'supplemental/allocator-diagnostic'; diag_dir.mkdir(exist_ok=False)
    shutil.copyfile(BUILD,diag_dir/'build-receipt-v1.json'); shutil.copyfile(HELPER,diag_dir/'telemetry-allocator-diagnostic')
    guest=candidate/'supplemental/guest_full_truststore_v1.sh'; guest_text=guest.read_text()
    expected="if indexed['binaries/telemetry-extension']['sha256']!=m['canonical_build']['extension_sha256'] or indexed['binaries/telemetry-limit-launcher']['sha256']!=m['canonical_build']['launcher_sha256'] or indexed['binaries/remote_trace_probe']['sha256']!=m['probe_binaries']['remote_trace_probe']['sha256']:raise SystemExit('candidate binary identity mismatch')"
    replacement="""diag=m.get('diagnostic_helper')
if not isinstance(diag,dict) or diag.get('classification')!='UNQUALIFIED_LOCAL_ALLOCATOR_STACK_DIAGNOSTIC_ONLY' or indexed['binaries/telemetry-extension']['sha256']!=diag.get('binary_sha256'):raise SystemExit('diagnostic helper identity mismatch')
if indexed['binaries/telemetry-limit-launcher']['sha256']!=m['canonical_build']['launcher_sha256'] or indexed['binaries/remote_trace_probe']['sha256']!=m['probe_binaries']['remote_trace_probe']['sha256']:raise SystemExit('candidate binary identity mismatch')
if diag.get('vm_pad_bytes') not in (0,1048576):raise SystemExit('unsupported diagnostic VM pad')"""
    if guest_text.count(expected)!=1: raise ValueError('expected guest binary validation line not unique')
    guest_text=guest_text.replace(expected,replacement)
    guest_text=guest_text.replace("'helper_sha256':indexed['binaries/telemetry-extension']['sha256']", "'helper_sha256':indexed['binaries/telemetry-extension']['sha256'],'diagnostic_role':diag['classification'],'diagnostic_vm_pad_bytes':diag['vm_pad_bytes']")
    needle='--env QUALIFICATION_CONTAINER_IMAGE="$IMAGE" "$IMAGE" python3'; add='--env QUALIFICATION_CONTAINER_IMAGE="$IMAGE" --env GRANULAR_ALLOC_DIAGNOSTIC_VM_PAD_BYTES="$DIAGNOSTIC_VM_PAD_BYTES" "$IMAGE" python3'
    if guest_text.count(needle)!=1: raise ValueError('docker env insertion point not unique')
    guest_text=guest_text.replace(needle,add)
    needle2='set +e\ndocker run'; add2='DIAGNOSTIC_VM_PAD_BYTES=$(python3 - "$WORK/candidate/candidate-manifest.json" <<\'PYDIAG\'\nimport json,sys\nprint(json.load(open(sys.argv[1]))["diagnostic_helper"]["vm_pad_bytes"])\nPYDIAG\n)\nset +e\ndocker run'
    if guest_text.count(needle2)!=1: raise ValueError('docker invocation boundary not unique')
    guest_text=guest_text.replace(needle2,add2); safe_replace_bytes(guest,guest_text.encode())
    m['candidate_id']=f'current-platform-group-allocator-stack-diagnostic-{label}'
    m['scope']='UNQUALIFIED_LOCAL_ALLOCATOR_STACK_DIAGNOSTIC_REPLAY_OF_CURRENT_FULL_PRESSURE'
    m['diagnostic_helper']={'classification':'UNQUALIFIED_LOCAL_ALLOCATOR_STACK_DIAGNOSTIC_ONLY','binary_sha256':sha(staged_helper),'bytes':staged_helper.stat().st_size,'build_receipt_path':'supplemental/allocator-diagnostic/build-receipt-v1.json','build_receipt_sha256':sha(diag_dir/'build-receipt-v1.json'),'canonical_build_extension_sha256':BASE_HELPER,'vm_pad_bytes':pad,'vm_pad_semantics':'PROT_NONE|MAP_NORESERVE address-space reservation; synthetic diagnostic only, not qualification evidence'}
    row_by={r['path']:r for r in m['files']}
    for rel in ('binaries/telemetry-extension','supplemental/guest_full_truststore_v1.sh'):
        p=candidate/rel; row_by[rel]={'path':rel,'bytes':p.stat().st_size,'sha256':sha(p)}
    for p in sorted(diag_dir.iterdir()):
        rel=str(p.relative_to(candidate)); row_by[rel]={'path':rel,'bytes':p.stat().st_size,'sha256':sha(p)}
    m['files']=sorted(row_by.values(),key=lambda r:r['path'])
    safe_replace_bytes(candidate/'candidate-manifest.json',(json.dumps(m,indent=2,sort_keys=True)+'\n').encode()); verify_manifest(candidate,m)
    run_label='run-003' if label=='pad0' else 'run-004'
    cmd=['python3',str(PREPARER),'--parent-disk',str(PARENT),'--parent-sha256','5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7','--parent-seal',str(SEAL),'--parent-guard-receipt',str(PARENT_GUARD),'--candidate-root',str(candidate),'--candidate-manifest-sha256',sha(candidate/'candidate-manifest.json'),'--host-guard',str(HOST_GUARD),'--work-dir',str(work),'--output-share',str(output),'--run-label',run_label]
    result=subprocess.run(cmd,cwd=ROOT,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
    prep=readj(work/'preparation-receipt.json')
    if prep.get('status')!='PREPARED_NOT_LAUNCHED' or prep.get('vm_launched') is not False or prep.get('candidate_manifest_sha256')!=sha(candidate/'candidate-manifest.json'): raise ValueError('prepared run receipt does not bind staged candidate')
    return {'candidate_id':m['candidate_id'],'candidate_manifest':ident(candidate/'candidate-manifest.json'),'pad_bytes':pad,'work_receipt':ident(work/'preparation-receipt.json'),'output_share':str(output.relative_to(ROOT)),'launch_script':ident(work/'launch-through-guard.sh'),'preparer_stdout':result.stdout.strip()}
def main():
    if sha(BASE/'candidate-manifest.json')!=BASE_SHA: raise SystemExit('BASE_RUN002_MANIFEST_HASH_MISMATCH')
    build=readj(BUILD)
    if build.get('status')!='DIAGNOSTIC_X86_64_BUILD_SUCCEEDED_UNEXECUTED' or build.get('classification')!='UNQUALIFIED_LOCAL_ALLOCATOR_STACK_DIAGNOSTIC_ONLY' or build.get('runtime_execution_performed') is not False or sha(HELPER)!=build.get('binary',{}).get('sha256'): raise SystemExit('DIAGNOSTIC_BUILD_RECEIPT_OR_BINARY_INVALID')
    if sha(ROOT/'evidence/source/freeze.json')!='8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3' or sha(ROOT/'evidence/build/manifest.json')!='058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976': raise SystemExit('CURRENT_CANONICAL_BUILD_CONTEXT_CHANGED')
    results=[stage_variant(0,'pad0'),stage_variant(1048576,'pad1m')]
    print(json.dumps({'status':'DIAGNOSTIC_PRESSURE_VARIANTS_PREPARED_NOT_LAUNCHED','classification':'UNQUALIFIED_LOCAL_DIAGNOSTIC_ONLY','variants':results,'vm_launched':False,'docker_started':False,'cloud_invocation_performed':False},sort_keys=True))
if __name__=='__main__': main()
