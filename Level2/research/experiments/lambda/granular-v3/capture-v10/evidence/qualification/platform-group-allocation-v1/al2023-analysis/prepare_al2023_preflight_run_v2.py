#!/usr/bin/env python3
"""Prepare (never launch) a no-NIC AL2023 Python/library preflight VM run."""
from __future__ import annotations
import argparse,hashlib,json,os,re,shlex,shutil,subprocess,uuid
from pathlib import Path,PurePosixPath

HERE=Path(__file__).resolve().parent
PROJECT=Path(__file__).resolve().parents[4]
GROUP=PROJECT/'evidence/qualification/platform-group-allocation-v1'
PARENT_DISK=PROJECT/'evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2'
PARENT_SEAL=PROJECT/'evidence/qualification/memory-probe/full-bootstrap-x86-v3/supplemental-derived-parent-seal-v1.json'
PARENT_GUARD=PROJECT/'evidence/qualification/memory-probe/full-system-x86-v1/run-003/host-guard-offline.json'
HOST_GUARD=PROJECT/'evidence/qualification/memory-probe/full-system-x86-v1/vm_guard.py'
EXPECTED_PARENT='5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7'
EXPECTED_SEAL='1f76529994d8947ee269886c51c0345ba1fea486a948553b1550f31fed7e8021'
EXPECTED_GUARD='f3c7aece0c04a46fe1e3b0bad5851022aca33d898a34aecd78d94865afc67fb7'
EXPECTED_HOST_GUARD='f9e90f4c8cdfc035c4a10227dbd26f2a943fd71fe0757a6c403ef351c687d2f7'
BASE_ARCHIVE=HERE/'images/provided-al2023-linux-amd64-v1.tar'
BASE_RECEIPT=HERE/'images/provided-al2023-linux-amd64-v1-recovery.json'
OVERLAY=HERE/'images/python312-overlay-run001'
OVERLAY_MANIFEST=OVERLAY/'overlay-files.sha256.json'
CANDIDATE=GROUP/'full-pressure/candidate-run002'
DIAGNOSTIC=GROUP/'allocator-diagnostic/build-output/lambda/telemetry-allocator-diagnostic'
DIAGNOSTIC_RECEIPT=GROUP/'allocator-diagnostic/build-receipt-v1.json'
GUEST_RUNNER=HERE/'guest_al2023_compat_preflight_v1.sh'


def sha(path:Path)->str:
 h=hashlib.sha256()
 with path.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def obj(p:Path):
 if p.is_symlink() or not p.is_file() or p.stat().st_size>32*1024*1024:raise ValueError(f'expected bounded regular file: {p}')
 d=json.loads(p.read_text())
 if not isinstance(d,dict):raise ValueError(f'expected JSON object: {p}')
 return d
def add_record(records,p:Path,label:str):
 records[label]={'path':str(p),'bytes':p.stat().st_size,'sha256':sha(p)}
def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--run-label',default='preflight-run002');a=ap.parse_args()
 if a.run_label!='preflight-run002':ap.error('this immutable preparation script accepts only preflight-run002')
 work=HERE/f'{a.run_label}-work'
 output=HERE/f'{a.run_label}-output'
 if work.exists() or work.is_symlink() or output.exists() or output.is_symlink():ap.error('work/output already exists; preserve and select a fresh namespace')
 if sha(PARENT_DISK)!=EXPECTED_PARENT or sha(PARENT_SEAL)!=EXPECTED_SEAL or sha(PARENT_GUARD)!=EXPECTED_GUARD or sha(HOST_GUARD)!=EXPECTED_HOST_GUARD:ap.error('reviewed offline parent/seal/guard identity mismatch')
 seal=obj(PARENT_SEAL);guard=obj(PARENT_GUARD)
 if seal.get('status')!='POWERED_OFF_AND_SEALED' or seal.get('offline_boot_completed') is not True or seal.get('parent_disk_sha256')!=EXPECTED_PARENT:ap.error('parent is not the exact offline sealed parent')
 if guard.get('status')!='PROCESS_EXITED' or guard.get('process_exit_code')!=0 or guard.get('process_reaped') is not True:ap.error('parent host process lacks clean exit/reap evidence')
 base_rec=obj(BASE_RECEIPT);ov=obj(OVERLAY_MANIFEST);ov_verify=obj(OVERLAY_VERIFICATION);cand=obj(CANDIDATE/'candidate-manifest.json');diag=obj(DIAGNOSTIC_RECEIPT)
 if base_rec.get('verification',{}).get('archive_sha256')!=sha(BASE_ARCHIVE):ap.error('base image archive recovery receipt mismatch')
 if ov.get('status')!='SELECTED_PYTHON_OVERLAY_EXTRACTED_HASHED' or ov.get('mount_target')!='/var/lang':ap.error('Python overlay is not extracted/hashed with expected target')
 if ov_verify.get('status')!='INDEPENDENT_SELECTED_OVERLAY_HASH_VERIFICATION_PASSED' or ov_verify.get('overlay_manifest_sha256')!=sha(OVERLAY_MANIFEST) or ov_verify.get('verified_file_count')!=ov.get('regular_file_count'):ap.error('independent overlay verification receipt mismatch')
 if cand.get('candidate_id')!='current-platform-group-full-pressure-v2' or cand.get('classification')!='NOT_CANONICAL_NOT_ADMISSION' or cand.get('admission_eligible') is not False:ap.error('candidate identity/classification invalid')
 for row in cand.get('files',[]):
  rel=PurePosixPath(row['path']);p=CANDIDATE.joinpath(*rel.parts)
  if rel.is_absolute() or '..' in rel.parts or p.is_symlink() or not p.is_file() or p.stat().st_size!=row['bytes'] or sha(p)!=row['sha256']:ap.error('candidate input file mismatch: '+row['path'])
 diagbin=DIAGNOSTIC/'bootstrap';expected_diag='77358a57464200bdcb3cae76d2983f2b821f865886642fff6d7216310a4069ec'
 if diag.get('binary',{}).get('sha256')!=expected_diag or sha(diagbin)!=expected_diag:ap.error('separate diagnostic ELF identity mismatch')
 if GUEST_RUNNER.is_symlink() or not GUEST_RUNNER.is_file():ap.error('guest runner missing or unsafe')
 for name in ('hdiutil','qemu-img','qemu-system-x86_64'):
  if shutil.which(name) is None:ap.error(f'local prep tool missing: {name}')
 work.mkdir(mode=0o700);output.mkdir(mode=0o777);os.chmod(output,0o777)
 tools=work/'tools';seed=work/'seed';images=work/'input-images'
 tools.mkdir();seed.mkdir();images.mkdir()
 # Copy only the base image and its verification receipt. Donor archive is not needed in guest.
 copied={}
 for src in (BASE_ARCHIVE,BASE_RECEIPT):
  dst=images/src.name
  shutil.copyfile(src,dst);shutil.copystat(src,dst)
  if sha(dst)!=sha(src):raise ValueError('copied guest image input changed: '+src.name)
  copied[src.name]={'bytes':dst.stat().st_size,'sha256':sha(dst)}
 shutil.copyfile(HOST_GUARD,tools/'vm_guard.py')
 shutil.copyfile(GUEST_RUNNER,tools/'guest_al2023_compat_preflight_v1.sh')
 (tools/'launch_preflight.sh').write_text('''#!/bin/bash\nset -Eeuo pipefail\numask 077\nexec bash /mnt/qual-tools/guest_al2023_compat_preflight_v1.sh \\\n  /mnt/qual-images \\\n  /mnt/qual-overlay \\\n  '''+sha(OVERLAY_MANIFEST)+''' \\\n  /mnt/qual-fixture-source \\\n  /mnt/qual-candidate \\\n  /mnt/qual-diagnostic \\\n  /mnt/qual-output/preflight-run001\n''')
 for p in tools.iterdir():p.chmod(0o700)
 (seed/'meta-data').write_text('instance-id: al2023-'+a.run_label+'\nlocal-hostname: al2023-preflight\n')
 (seed/'user-data').write_text('''#cloud-config\nruncmd:\n  - [ bash, -ec, "systemctl disable --now edinburgh-x86-qualification.service || true" ]\n  - [ bash, -ec, "test -e /var/lib/edinburgh-x86-qualification/test-done" ]\n  - [ bash, -ec, "mkdir -p /mnt/qual-images /mnt/qual-overlay /mnt/qual-candidate /mnt/qual-fixture-source /mnt/qual-diagnostic /mnt/qual-tools /mnt/qual-output && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-images /mnt/qual-images && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-overlay /mnt/qual-overlay && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-candidate /mnt/qual-candidate && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-fixture-source /mnt/qual-fixture-source && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-diagnostic /mnt/qual-diagnostic && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-tools /mnt/qual-tools && mount -t 9p -o trans=virtio,version=9p2000.L qual-output /mnt/qual-output && exec bash /mnt/qual-tools/launch_preflight.sh" ]\npower_state:\n  mode: poweroff\n  message: AL2023 local Python and native-loader preflight finished\n  timeout: 30\n  condition: true\n''')
 iso=work/'seed.iso';subprocess.run(['hdiutil','makehybrid','-o',str(iso),'-iso','-joliet','-default-volume-name','CIDATA',str(seed)],check=True)
 overlay=work/f'al2023-preflight-overlay-{a.run_label}.qcow2';subprocess.run(['qemu-img','create','-f','qcow2','-F','qcow2','-b',str(PARENT_DISK),str(overlay),'16G'],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 qmp=f'/tmp/edinburgh-qual-al2023-preflight-{a.run_label}-{uuid.uuid4().hex}.sock'
 if not qmp.startswith('/tmp/edinburgh-qual-') or not qmp.endswith('.sock') or len(qmp.encode())>=100 or '/../' in qmp:raise ValueError('QMP path outside guarded format')
 qmpf=work/'qmp-path.txt';qmpf.write_text(qmp+'\n')
 wrapper=work/'run-al2023-preflight-no-nic.sh'
 virtfs=[(images,'qual-images',True),(OVERLAY,'qual-overlay',True),(CANDIDATE,'qual-candidate',True),(CANDIDATE/'source/python','qual-fixture-source',True),(DIAGNOSTIC,'qual-diagnostic',True),(tools,'qual-tools',True),(output,'qual-output',False)]
 lines=['#!/bin/bash','set -euo pipefail','umask 077','exec qemu-system-x86_64 \\n  -machine q35 -accel tcg,thread=multi -cpu max -smp 2 -m 2G \\n  -drive file='+shlex.quote(str(overlay))+',if=virtio,format=qcow2 \\n  -drive file='+shlex.quote(str(iso))+',media=cdrom,readonly=on']
 for path,tag,ro in virtfs:lines.append('  -virtfs local,path='+shlex.quote(str(path))+',mount_tag='+tag+',security_model=none'+(',readonly=on' if ro else '')+' \\n')
 lines[-1]=lines[-1].removesuffix(' \\n')
 lines.append('  -nic none -nographic -monitor none -qmp unix:'+shlex.quote(qmp)+',server=on,wait=off \\n  -serial file:'+shlex.quote(str(work/'serial.log')))
 wrapper.write_text('\n'.join(lines)+'\n');wrapper.chmod(0o700)
 launch=work/'launch-through-guard.sh';launch.write_text('#!/bin/bash\nset -euo pipefail\nexec python3 '+shlex.quote(str(tools/'vm_guard.py'))+' --phase '+a.run_label+' --work '+shlex.quote(str(work))+' --max-seconds 1800 --qmp-path-file '+shlex.quote(str(qmpf))+' -- '+shlex.quote(str(wrapper))+'\n');launch.chmod(0o700)
 files={}
 for p in (iso,overlay,wrapper,launch,tools/'vm_guard.py',tools/'guest_al2023_compat_preflight_v1.sh',tools/'launch_preflight.sh',seed/'user-data',seed/'meta-data',qmpf):add_record(files,p,str(p.relative_to(PROJECT)))
 receipt={'schema_version':1,'status':'PREPARED_NOT_LAUNCHED','classification':'LOCAL_RUNTIME_COMPATIBILITY_PREFLIGHT_ONLY','admission_eligible':False,'run_label':a.run_label,'work_dir':str(work.relative_to(PROJECT)),'output_dir':str(output.relative_to(PROJECT)),'parent_disk':{'path':str(PARENT_DISK.relative_to(PROJECT)),'bytes':PARENT_DISK.stat().st_size,'sha256':EXPECTED_PARENT},'parent_seal':{'path':str(PARENT_SEAL.relative_to(PROJECT)),'sha256':EXPECTED_SEAL},'parent_guard':{'path':str(PARENT_GUARD.relative_to(PROJECT)),'sha256':EXPECTED_GUARD},'host_guard':{'path':str(HOST_GUARD.relative_to(PROJECT)),'sha256':EXPECTED_HOST_GUARD},'base_image':{'reference':base_rec['image_reference'],'archive_sha256':base_rec['verification']['archive_sha256'],'config_sha256':base_rec['verification']['config_sha256']},'overlay':{'path':str(OVERLAY.relative_to(PROJECT)),'manifest_sha256':sha(OVERLAY_MANIFEST),'entry_count':ov['entry_count'],'file_count':ov['regular_file_count'],'file_bytes':ov['declared_and_written_file_bytes'],'independent_verification_receipt':str(OVERLAY_VERIFICATION.relative_to(PROJECT)),'independent_verification_sha256':sha(OVERLAY_VERIFICATION)},'candidate':{'path':str(CANDIDATE.relative_to(PROJECT)),'manifest_sha256':sha(CANDIDATE/'candidate-manifest.json'),'candidate_id':cand['candidate_id'],'source_freeze_sha256':cand['source_freeze_sha256'],'canonical_build_manifest_sha256':cand['canonical_build_manifest_sha256'],'classification':cand['classification'],'admission_eligible':cand['admission_eligible']},'diagnostic_elf':{'path':str(DIAGNOSTIC.relative_to(PROJECT))+'/bootstrap','sha256':expected_diag,'is_separate_from_production_candidate':True},'guest_limits':{'architecture':'x86_64','network':'none','vcpus':2,'memory_bytes':2147483648,'container_memory':'192m','container_pids':96,'container_read_only':True,'worker_or_pressure_fixture_run':False},'seed_iso':{'path':str(iso.relative_to(PROJECT)),'bytes':iso.stat().st_size,'sha256':sha(iso)},'qcow_overlay':{'path':str(overlay.relative_to(PROJECT)),'bytes':overlay.stat().st_size,'sha256':sha(overlay)},'prepared_inputs':copied,'prepared_files':files,'guarded_launch':{'path':str(launch.relative_to(PROJECT)),'sha256':sha(launch)},'qemu_wrapper':{'path':str(wrapper.relative_to(PROJECT)),'sha256':sha(wrapper)},'vm_launched':False,'docker_started':False,'lambda_invoked':False,'purpose':'Verify exact pinned AL2023 Python/SSL/CA imports and native dynamic-library resolution before any bounded fixture or pressure run.'}
 for shell_path in (wrapper,launch,tools/'launch_preflight.sh',tools/'guest_al2023_compat_preflight_v1.sh'):
  checked=subprocess.run(['bash','-n',str(shell_path)],capture_output=True,text=True,check=False)
  if checked.returncode:raise ValueError('bash -n failed for '+str(shell_path)+': '+checked.stderr)
 (work/'preparation-receipt.json').write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'status':receipt['status'],'work_dir':receipt['work_dir'],'output_dir':receipt['output_dir'],'seed_iso_sha256':receipt['seed_iso']['sha256'],'qcow_overlay_bytes':receipt['qcow_overlay']['bytes'],'launch_script':receipt['guarded_launch']['path'],'vm_launched':False},sort_keys=True))
if __name__=='__main__':main()
