#!/usr/bin/env python3
"""Prepare a no-NIC QEMU overlay, seed ISO, and guarded launch (never launch it)."""
import argparse, hashlib, json, os, re, shlex, shutil, subprocess, uuid
from pathlib import Path, PurePosixPath

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
PARENT_DISK=ROOT/'evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2'
PARENT_SEAL=ROOT/'evidence/qualification/memory-probe/full-bootstrap-x86-v3/supplemental-derived-parent-seal-v1.json'
PARENT_GUARD=ROOT/'evidence/qualification/memory-probe/full-system-x86-v1/run-003/host-guard-offline.json'
HOST_GUARD=ROOT/'evidence/qualification/memory-probe/full-system-x86-v1/vm_guard.py'
EXPECTED_PARENT='5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7'
EXPECTED_SEAL='1f76529994d8947ee269886c51c0345ba1fea486a948553b1550f31fed7e8021'
EXPECTED_GUARD='f3c7aece0c04a46fe1e3b0bad5851022aca33d898a34aecd78d94865afc67fb7'
EXPECTED_HOST_GUARD='f9e90f4c8cdfc035c4a10227dbd26f2a943fd71fe0757a6c403ef351c687d2f7'

def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def obj(p):
    if p.is_symlink() or not p.is_file() or p.stat().st_size>32*1024*1024:raise ValueError(f'expected bounded regular file: {p}')
    v=json.loads(p.read_bytes())
    if not isinstance(v,dict):raise ValueError(f'expected JSON object: {p}')
    return v

def validate_candidate(root, expected):
    mf=root/'candidate-manifest.json'
    if mf.is_symlink() or not mf.is_file() or sha(mf)!=expected:raise ValueError('candidate manifest hash mismatch')
    m=obj(mf)
    if (m.get('candidate_id')!='platform-group-allocation-current-8b178c97-v6'
        or m.get('status')!='STAGED_NOT_EXECUTED' or m.get('classification')!='NOT_CANONICAL_NOT_ADMISSION'
        or m.get('admission_eligible') is not False):raise ValueError('candidate identity/classification mismatch')
    rows=m.get('files')
    if not isinstance(rows,list) or not rows:raise ValueError('candidate inventory missing/empty')
    seen=set()
    for r in rows:
        rel=r.get('path') if isinstance(r,dict) else None
        p=PurePosixPath(rel) if isinstance(rel,str) else None
        if p is None or not rel or p.is_absolute() or '..' in p.parts or rel in seen:raise ValueError(f'unsafe/duplicate candidate path {rel!r}')
        seen.add(rel); t=root
        for part in p.parts:
            t=t/part
            if t.is_symlink():raise ValueError(f'candidate symlink {rel}')
        t=t.resolve(strict=True); t.relative_to(root)
        if not t.is_file() or t.stat().st_size!=r.get('bytes') or sha(t)!=r.get('sha256'):raise ValueError(f'candidate file mismatch {rel}')
    expected_files={'source/evidence/source/freeze.json':'8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3',
                    'source/evidence/build/manifest.json':'058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976',
                    'binaries/telemetry-limit-launcher':'13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb',
                    'binaries/telemetry-extension':'5a6c9f40a8ae6466e74f60515051fe88843dde3ae4acede1b5072a269f6332b2',
                    'supplemental/platform_batch_export_fixture_v1.py':'4717d5fa6dc8cbf911990947a984a24c4ea7d5e832275bd2a5c938d36df497c0',
                    'supplemental/base-pressure_v4_protocol_fixture.py':'e3cf68514cc06121c3618376f48635fd0523a0f07adb11b81deb177289628984'}
    by={r['path']:r['sha256'] for r in rows}
    if any(by.get(k)!=v for k,v in expected_files.items()):raise ValueError('candidate does not bind current requested source/build/harness artifacts')
    required={x for x in by if x.startswith('source/python/')}
    if not {'source/python/actions.py','source/python/helper_capture.py','source/python/exporter_memory_fixture.py','source/python/telemetry_memory_fixture.py'}<=required:
        raise ValueError('candidate source snapshot incomplete')
    return m

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--candidate-root',type=Path,required=True)
    p.add_argument('--candidate-manifest-sha256',required=True)
    p.add_argument('--parent-disk-sha256',required=True)
    p.add_argument('--parent-seal-sha256',required=True)
    p.add_argument('--parent-guard-sha256',required=True)
    p.add_argument('--host-guard-sha256',required=True)
    p.add_argument('--run-label',required=True)
    a=p.parse_args()
    for key in ('candidate_manifest_sha256','parent_disk_sha256','parent_seal_sha256','parent_guard_sha256','host_guard_sha256'):
        if re.fullmatch('[0-9a-f]{64}',getattr(a,key)) is None:p.error(f'--{key.replace("_","-")} must be lowercase SHA-256')
    if a.run_label!='run-006':p.error('fresh namespace accepts only run-006')
    cand=a.candidate_root.resolve(strict=True)
    if a.candidate_root.is_symlink():p.error('candidate root may not be a symlink')
    try: manifest=validate_candidate(cand,a.candidate_manifest_sha256)
    except Exception as e:p.error(str(e))
    for path,digest,label in ((PARENT_DISK,a.parent_disk_sha256,'parent disk'),(PARENT_SEAL,a.parent_seal_sha256,'parent seal'),
                              (PARENT_GUARD,a.parent_guard_sha256,'parent guard'),(HOST_GUARD,a.host_guard_sha256,'host guard')):
        if path.is_symlink() or not path.is_file() or sha(path)!=digest:p.error(f'{label} identity mismatch')
    if (a.parent_disk_sha256!=EXPECTED_PARENT or a.parent_seal_sha256!=EXPECTED_SEAL
        or a.parent_guard_sha256!=EXPECTED_GUARD or a.host_guard_sha256!=EXPECTED_HOST_GUARD):p.error('parent or guard differs from reviewed exact artifact')
    seal=obj(PARENT_SEAL); guard=obj(PARENT_GUARD)
    if (seal.get('status')!='POWERED_OFF_AND_SEALED' or seal.get('offline_boot_completed') is not True
        or seal.get('parent_disk_sha256')!=EXPECTED_PARENT or seal.get('parent_disk_bytes')!=PARENT_DISK.stat().st_size
        or guard.get('status')!='PROCESS_EXITED' or guard.get('process_exit_code')!=0 or guard.get('process_reaped') is not True):
        p.error('parent seal/guard lifecycle proof invalid (does not imply prior fixture passed)')
    work=HERE/'run-006-work'; output=HERE/'run-006-output'
    if work.exists() or work.is_symlink() or output.exists() or output.is_symlink():p.error('run-006 prep/output exists; preserve it and choose a new candidate namespace')
    for tool in ('hdiutil','qemu-img','qemu-system-x86_64'):
        if shutil.which(tool) is None:p.error(f'required local prep tool missing: {tool}')
    work.mkdir(mode=0o700); output.mkdir(mode=0o777); os.chmod(output,0o777)
    tools=work/'tools'; seed=work/'seed'; tools.mkdir(); seed.mkdir()
    guest=cand/'supplemental/run_platform_group_fixture_v1.sh'
    if guest.is_symlink() or not guest.is_file():p.error('candidate guest runner absent')
    shutil.copyfile(guest,tools/'run_platform_group_fixture_v1.sh')
    shutil.copyfile(HOST_GUARD,tools/'vm_guard.py')
    (seed/'meta-data').write_text('instance-id: iid-platform-group-allocation-v1-'+uuid.uuid4().hex+'\nlocal-hostname: platform-group-allocation-v1\n')
    (seed/'user-data').write_text('''#cloud-config\nruncmd:\n  - [ bash, -ec, "systemctl disable --now edinburgh-x86-qualification.service || true" ]\n  - [ bash, -ec, "test -e /var/lib/edinburgh-x86-qualification/test-done" ]\n  - [ bash, -ec, "mkdir -p /mnt/qual-candidate /mnt/qual-tools /mnt/qual-output && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-candidate /mnt/qual-candidate && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-tools /mnt/qual-tools && mount -t 9p -o trans=virtio,version=9p2000.L qual-output /mnt/qual-output && exec bash /mnt/qual-tools/run_platform_group_fixture_v1.sh" ]\npower_state:\n  mode: poweroff\n  message: platform batch fixture finished\n  timeout: 30\n  condition: true\n''')
    iso=work/'seed.iso'
    subprocess.run(['hdiutil','makehybrid','-o',str(iso),'-iso','-joliet','-default-volume-name','CIDATA',str(seed)],check=True)
    overlay=work/'platform-group-allocation-v1-overlay.qcow2'
    subprocess.run(['qemu-img','create','-f','qcow2','-F','qcow2','-b',str(PARENT_DISK),str(overlay),'16G'],check=True)
    qmp=f'/tmp/edinburgh-qual-platform-group-allocation-{uuid.uuid4().hex}.sock'
    if (not qmp.startswith('/tmp/edinburgh-qual-') or not qmp.endswith('.sock')
        or len(qmp.encode('utf-8'))>=100 or '/../' in qmp):
        p.error('generated QMP socket path fails the pinned vm_guard preflight constraints')
    qmpf=work/'qmp-path.txt'; qmpf.write_text(qmp+'\n')
    wrapper=work/'run-platform-group-allocation-v1-no-nic.sh'
    wrapper.write_text('#!/bin/bash\nset -euo pipefail\numask 077\nexec qemu-system-x86_64 \\\n  -machine q35 -accel tcg,thread=multi -cpu max -smp 2 -m 2G \\\n  -drive file='+shlex.quote(str(overlay))+',if=virtio,format=qcow2 \\\n  -drive file='+shlex.quote(str(iso))+',media=cdrom,readonly=on \\\n  -virtfs local,path='+shlex.quote(str(cand))+',mount_tag=qual-candidate,security_model=none,readonly=on \\\n  -virtfs local,path='+shlex.quote(str(tools))+',mount_tag=qual-tools,security_model=none,readonly=on \\\n  -virtfs local,path='+shlex.quote(str(output))+',mount_tag=qual-output,security_model=none \\\n  -nic none -nographic -monitor none -qmp unix:'+shlex.quote(qmp)+',server=on,wait=off \\\n  -serial file:'+shlex.quote(str(work/'serial.log'))+'\n')
    wrapper.chmod(0o700)
    launch=work/'launch-through-guard.sh'
    launch.write_text('#!/bin/bash\nset -euo pipefail\nexec python3 '+shlex.quote(str(tools/'vm_guard.py'))+' --phase platform-group-allocation-run-006 --work '+shlex.quote(str(work))+' --max-seconds 1800 --qmp-path-file '+shlex.quote(str(qmpf))+' -- '+shlex.quote(str(wrapper))+'\n')
    launch.chmod(0o700)
    files={str(x.relative_to(ROOT)):{'bytes':x.stat().st_size,'sha256':sha(x)} for x in (iso,overlay,wrapper,launch,tools/'vm_guard.py',tools/'run_platform_group_fixture_v1.sh',seed/'user-data',seed/'meta-data')}
    receipt={'schema_version':1,'status':'PREPARED_NOT_LAUNCHED','classification':'NOT_CANONICAL_NOT_ADMISSION','admission_eligible':False,
      'candidate_id':manifest['candidate_id'],'candidate_manifest_sha256':a.candidate_manifest_sha256,'candidate_path':str(cand),
      'source_freeze_sha256':manifest['source_freeze_sha256'],'build_manifest_sha256':manifest['build_manifest_sha256'],
      'parent_disk':{'path':str(PARENT_DISK.relative_to(ROOT)),'bytes':PARENT_DISK.stat().st_size,'sha256':a.parent_disk_sha256},
      'parent_seal':{'path':str(PARENT_SEAL.relative_to(ROOT)),'sha256':a.parent_seal_sha256},
      'parent_guard_receipt':{'path':str(PARENT_GUARD.relative_to(ROOT)),'sha256':a.parent_guard_sha256},
      'host_guard_script':{'path':str(HOST_GUARD.relative_to(ROOT)),'sha256':a.host_guard_sha256},
      'work_dir':str(work.relative_to(ROOT)),'output_share':str(output.relative_to(ROOT)),'output_share_mode':oct(output.stat().st_mode & 0o777),
      'guest':{'architecture':'x86_64','accelerator':'tcg,thread=multi','vcpus':2,'ram_bytes':2147483648,'nic':'none',
        'container_image':'python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d',
        'helper_rust_allocator_bytes':manifest['limits']['helper_rust_allocator_bytes'],'helper_address_space_bytes':manifest['limits']['helper_address_space_bytes'],
        'worker_heap_bytes':manifest['limits']['worker_heap_bytes'],'combined_accounting_bytes':manifest['limits']['combined_accounting_bytes']},
      'qemu_wrapper':{'path':str(wrapper.relative_to(ROOT)),'sha256':sha(wrapper)},'guarded_launch':{'path':str(launch.relative_to(ROOT)),'sha256':sha(launch)},
      'seed_iso':{'path':str(iso.relative_to(ROOT)),'bytes':iso.stat().st_size,'sha256':sha(iso)},
      'overlay':{'path':str(overlay.relative_to(ROOT)),'bytes':overlay.stat().st_size,'sha256':sha(overlay)},
      'prepared_files':files,'vm_launched':False,'docker_started':False,'parent_fixture_result':'historical_failure_exit_1_preserved'}
    (work/'preparation-receipt.json').write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n')
    (tools/'preparation-receipt.json').write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n')
    print(json.dumps({'status':receipt['status'],'candidate_manifest_sha256':a.candidate_manifest_sha256,'work_dir':receipt['work_dir'],'launch_script':receipt['guarded_launch']['path'],'vm_launched':False},sort_keys=True))

if __name__=='__main__':main()
