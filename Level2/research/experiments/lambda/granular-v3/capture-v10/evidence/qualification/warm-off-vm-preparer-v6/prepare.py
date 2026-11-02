#!/usr/bin/env python3
"""Prepare a separately named paced offline Linux diagnostic. Never launch the VM."""
import argparse, hashlib, json, os, shlex, shutil, subprocess, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
Q=ROOT/'evidence/qualification'
PACKET=Q/'warm-off-session-reproduction-candidate-v1'
FOLLOWUP=Q/'warm-off-observed-shape-candidate-v2'
AN=Q/'platform-group-allocation-v1/al2023-analysis'
CAN=AN/'warm20-run011-candidate'
PARENT=Q/'memory-probe/full-system-x86-v1/run-003/offline-run.qcow2'
GUARD=Q/'memory-probe/full-system-x86-v1/vm_guard.py'
HERE=Path(__file__).resolve().parent
WORK=HERE/'warm-off-run004-work'
OUT=HERE/'warm-off-run004-output'
DIAG=HERE/'warm-off-run004-diagnostic'
FLOOR=51539607552
FOLLOWUP_INVENTORY_SHA='5f8496e2c070a26f8380767101f93d3af95389d3d5891b003a0f8486f0957485'
FOLLOWUP_MANIFEST_SHA='57dfacf4e6172b273861939e5576cc0e4d6f6e6ba76d07afe87a81688fed86d9'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def pin(p,d):
 if p.is_symlink() or not p.is_file() or sha(p)!=d:raise ValueError('Pinned file differs: '+str(p))
def copy(p,dst):
 if p.is_symlink() or not p.is_file():raise ValueError('Not regular: '+str(p))
 dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dst)
 if sha(p)!=sha(dst):raise ValueError('Copy differs')
 return dst
def write(p,s):p.write_text(s);return p
def adapt_guest(text):
 # This body is passed to Docker sh -c inside a single-quoted host argument.
 replacements=[
  ('"warm_off_protocol_fixture"): importlib.import_module(mod)',
   '"warm_off_protocol_fixture","observed_artifact_shape","allocator_failure_interval"): importlib.import_module(mod)'),
  ('--timeout-seconds 120 --rounds 20\n',
   '--timeout-seconds 120 --rounds 20 --sampler-window-seconds 13 --helper-mmap-threshold-bytes 131072\n'),
  ('--timeout-seconds 120 --rounds 2\n',
   '--timeout-seconds 120 --rounds 2 --helper-mmap-threshold-bytes 131072\n'),
 ]
 for name in ("warm_rc","fresh_rc"):
  old="printf "+chr(39)+"%s"+chr(92)+"n"+chr(39)+" \"$"+name+"\""
  new='printf "%s'+chr(92)+'n" "$'+name+'"'
  if old not in text:raise ValueError("Expected guest exit-code writer missing: "+name)
  text=text.replace(old,new,1)
 for before,after in replacements:
  if before not in text:raise ValueError("Expected guest template text missing: "+before)
  text=text.replace(before,after,1)
 if text.count("--sampler-window-seconds 13")!=1:raise ValueError("Warm-only 13-second setting mismatch")
 if text.count("--helper-mmap-threshold-bytes 131072")!=2:raise ValueError("Expected mmap threshold on both warm and fresh helper runs")
 if text.count("--rounds 2 --helper-mmap-threshold-bytes 131072")!=1:raise ValueError("Fresh two-round run must receive the helper-only threshold and remain unpaced")
 start=text.index(" -euc "+chr(39));end=text.index("  "+chr(39)+' > "$RESULTS_LOCAL/full-helper-pressure.stdout.log"')
 body=text[start:end]
 if "printf "+chr(39)+"%s"+chr(92)+"n"+chr(39) in body:
  raise ValueError("Single-quoted printf remains inside Docker sh-c body")
 return text

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--inventory-sha256',required=True);ap.add_argument('--build-result-sha256',required=True);ap.add_argument('--followup-inventory-sha256',required=True);ap.add_argument('--followup-manifest-sha256',required=True);a=ap.parse_args()
 if any(p.exists() or p.is_symlink() for p in (WORK,OUT,DIAG)):raise ValueError('Refusing existing run namespace')
 pin(PARENT,'5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7')
 pin(Q/'memory-probe/full-system-x86-v1/run-003/guest.qcow2','db9f11e98c04e0ed17066de0f43b59c5a0bc801122cac985d508f88cd875bfbb')
 pin(Q/'memory-probe/full-system-x86-v1/downloads-001/noble-server-cloudimg-amd64.img','04e8f2461a16a44e78a370284471f29616cdd9baf1893df25807b71f985b6c94')
 chain=json.loads(subprocess.check_output(['/opt/homebrew/bin/qemu-img','info','-U','--backing-chain','--output=json',str(PARENT)]))
 assert len(chain)==3 and all(r.get('format')=='qcow2' and not r.get('dirty-flag') for r in chain)
 pin(Q/'memory-probe/full-bootstrap-x86-v3/supplemental-derived-parent-seal-v1.json','1f76529994d8947ee269886c51c0345ba1fea486a948553b1550f31fed7e8021')
 pin(GUARD,'f9e90f4c8cdfc035c4a10227dbd26f2a943fd71fe0757a6c403ef351c687d2f7')
 pin(CAN/'candidate-manifest.json','368b75dddac42bc6750299c096ad2226ba50359f16a94d2cb0ea41f34c5a3888')
 pin(CAN/'binaries/telemetry-extension','197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219')
 pin(CAN/'binaries/telemetry-limit-launcher','13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb')
 image=AN/'preflight-run009-work/input-images'
 overlay=AN/'images/python312-overlay-run001'
 pin(image/'provided-al2023-linux-amd64-v1.tar','36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091')
 pin(overlay/'overlay-files.sha256.json','44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04')
 inv=PACKET/'source-inventory.json';br=PACKET/'probe/build-result.json';follow_inv=FOLLOWUP/'source-inventory.json';follow_manifest=FOLLOWUP/'candidate-manifest.json'
 pin(inv,a.inventory_sha256);pin(br,a.build_result_sha256);pin(follow_inv,a.followup_inventory_sha256);pin(follow_manifest,a.followup_manifest_sha256)
 assert a.inventory_sha256=='288672d5a158d12182d82d947cd098683fa3c252bcb3f577a901b25e57b2244b'
 assert a.build_result_sha256=='5c6ae40edd51eee36566c28ae3656077867d04a306c208542c05aaee6b8f8cfe'
 assert a.followup_inventory_sha256==FOLLOWUP_INVENTORY_SHA
 assert a.followup_manifest_sha256==FOLLOWUP_MANIFEST_SHA
 I=json.loads(inv.read_text());FI=json.loads(follow_inv.read_text());B=json.loads(br.read_text())
 assert B['status']=='BUILT_DIAGNOSTIC_ONLY_NOT_RUN' and B['input_hashes_unchanged'] is True
 binary=ROOT/B['binary'];pin(binary,B['sha256'])
 rows=I['packet_files'];follow_rows=FI['files']
 assert len(rows)==14 and sum(r['bytes'] for r in rows)<5242880
 assert FI['candidate_id']=='warm-off-observed-shape-followup-v2'
 assert FI['status']=='SOURCE_AND_LOCAL_REGRESSION_TESTS_ONLY_NOT_PREPARED_NOT_BUILT_NOT_RUN_IN_VM'
 assert len(follow_rows)==9 and sum(r['bytes'] for r in follow_rows)<200000
 for r in rows:
  p=ROOT/r['path'];p.relative_to(PACKET);pin(p,r['sha256']);assert p.stat().st_size==r['bytes']
 for r in follow_rows:
  p=FOLLOWUP/r['path'];p.relative_to(FOLLOWUP);pin(p,r['sha256']);assert p.stat().st_size==r['bytes']
 for name,digest in json.loads((PACKET/'probe/build-inputs.json').read_text())['inputs'].items():pin(ROOT/name,digest)
 free=shutil.disk_usage(ROOT).free
 if free<FLOOR:raise ValueError('Below unchanged 48 GiB floor')
 WORK.mkdir(mode=0o700);OUT.mkdir(mode=0o755);OUT.chmod(0o777);DIAG.mkdir(mode=0o755)
 baseline=DIAG/'baseline-source-v1'
 for r in rows:
  source=ROOT/r['path'];relative=source.relative_to(PACKET)
  copy(source,baseline/relative)
  if str(relative) not in {'fixture/warm_off_protocol_fixture.py','tools/compare_reports.py','tools/guest_al2023_warmoff_diagnostic_v1.sh'}:
   copy(source,DIAG/relative)
 copy(inv,baseline/'source-inventory.json');copy(br,DIAG/'probe/build-result.json')
 copy(binary,DIAG/'probe/build-lambda/warm-off-session-probe/bootstrap').chmod(0o755)
 follow_stage=DIAG/'observed-shape-candidate-v2'
 for r in follow_rows:copy(FOLLOWUP/r['path'],follow_stage/r['path'])
 copy(follow_inv,follow_stage/'source-inventory.json')
 copy(follow_manifest,follow_stage/'candidate-manifest.json')
 # Merge the reviewed follow-up fixture/helper/comparator at runtime import paths.
 copy(FOLLOWUP/'fixture/warm_off_protocol_fixture.py',DIAG/'fixture/warm_off_protocol_fixture.py')
 copy(FOLLOWUP/'fixture/observed_artifact_shape.py',DIAG/'fixture/observed_artifact_shape.py')
 copy(FOLLOWUP/'tools/compare_reports.py',DIAG/'tools/compare_reports.py')
 copy(FOLLOWUP/'tools/allocator_failure_interval.py',DIAG/'tools/allocator_failure_interval.py')
 guest_source=DIAG/'tools/guest_al2023_warmoff_diagnostic_v1.sh'
 copy(PACKET/'tools/guest_al2023_warmoff_diagnostic_v1.sh',guest_source)
 write(guest_source,adapt_guest(guest_source.read_text()))
 # Manifest only after all follow-up files and runtime overrides are staged.
 indexed=[{'path':str(p.relative_to(DIAG)),'sha256':sha(p),'bytes':p.stat().st_size} for p in sorted(DIAG.rglob('*')) if p.is_file()]
 manifest=write(DIAG/'vm-files.json',json.dumps(indexed,indent=2,sort_keys=True)+'\n')
 tools=WORK/'tools';tools.mkdir()
 guest=copy(guest_source,tools/'guest_al2023_warmoff_diagnostic_v1.sh')
 storage_guard_source=HERE/'storage_guard.py'
 if storage_guard_source.is_symlink() or not storage_guard_source.is_file():raise ValueError('Storage guard source is not a regular file')
 storage_guard=copy(storage_guard_source,tools/'storage_guard.py');storage_guard.chmod(0o700)
 # Verify every staged diagnostic byte inside Linux before opening the fixture.
 verify="""python3 - /mnt/qual-diagnostic <<'VERIFY_DIAGNOSTIC'
import hashlib,json,sys
from pathlib import Path
p=Path(sys.argv[1]);m=p/'vm-files.json'
assert hashlib.sha256(m.read_bytes()).hexdigest()==MANIFEST_PIN
rows=json.loads(m.read_text());expected={r['path'] for r in rows}|{'vm-files.json'}
assert {str(f.relative_to(p)) for f in p.rglob('*') if f.is_file()}==expected
assert not any(f.is_symlink() for f in p.rglob('*'))
for r in rows:
 f=p/r['path'];assert f.stat().st_size==r['bytes'] and hashlib.sha256(f.read_bytes()).hexdigest()==r['sha256']
VERIFY_DIAGNOSTIC
"""
 verify=verify.replace('MANIFEST_PIN',repr(sha(manifest)))
 launch='#!/bin/bash\nset -Eeuo pipefail\n'+verify+(DIAG/'tools/launch_pressure.sh').read_text().replace('warm-off-run001','warm-off-run004').split('umask 077\n',1)[1]
 write(tools/'launch_pressure.sh',launch).chmod(0o755)
 copy(GUARD,tools/'vm_guard.py')
 seed=WORK/'seed';seed.mkdir()
 copy(DIAG/'tools/seed-user-data.yaml',seed/'user-data')
 write(seed/'meta-data','instance-id: warm-off-run004-'+uuid.uuid4().hex+'\nlocal-hostname: warm-off-diagnostic\n')
 iso=WORK/'seed.iso'
 subprocess.run(['/usr/bin/hdiutil','makehybrid','-o',str(iso),'-iso','-joliet','-default-volume-name','CIDATA',str(seed)],check=True)
 child=WORK/'private-child.qcow2'
 subprocess.run(['/opt/homebrew/bin/qemu-img','create','-f','qcow2','-F','qcow2','-b',str(PARENT),str(child),'16G'],check=True)
 qmp='/tmp/edinburgh-qual-warm-off-'+uuid.uuid4().hex+'.sock'
 assert len(qmp.encode())<100
 write(WORK/'qmp-path.txt',qmp+'\n')
 argv=['bash',str(DIAG/'tools/run_al2023_no_nic.sh'),str(child),str(iso),str(image),str(overlay),str(CAN),str(DIAG),str(tools),str(OUT),qmp,str(WORK/'serial.log')]
 wrapper=write(WORK/'run-vm.sh','#!/bin/bash\nset -Eeuo pipefail\nexport PATH=/opt/homebrew/bin:/usr/bin:/bin\nexec '+shlex.join(argv)+'\n');wrapper.chmod(0o700)
 guardargv=['python3',str(tools/'vm_guard.py'),'--phase','warm-off-diagnostic','--work',str(WORK),'--max-seconds','1800','--qmp-path-file',str(WORK/'qmp-path.txt'),'--',str(wrapper)]
 write(WORK/'launch-guard.sh','#!/bin/bash\nset -Eeuo pipefail\nexec '+shlex.join(guardargv)+'\n').chmod(0o700)
 storage_argv=['python3',str(storage_guard),'--work',str(WORK),'--root',str(ROOT),'--floor-bytes',str(FLOOR),'--start-headroom-bytes',str(1024*1024*1024),'--stop-headroom-bytes',str(512*1024*1024),'--poll-ms','100','--receipt',str(WORK/'storage-guard-receipt.json'),'--cancel-receipt',str(WORK/'storage-cancel-receipt.json'),'--stdout',str(WORK/'storage-guard-command.stdout.log'),'--stderr',str(WORK/'storage-guard-command.stderr.log'),'--','/usr/bin/caffeinate','-i','bash',str(WORK/'launch-guard.sh')]
 write(WORK/'launch-storage-guard.sh','#!/bin/bash\nset -Eeuo pipefail\nexec '+shlex.join(storage_argv)+'\n').chmod(0o700)
 for p in [guest,tools/'launch_pressure.sh',wrapper,WORK/'launch-guard.sh',WORK/'launch-storage-guard.sh']:subprocess.run(['bash','-n',str(p)],check=True)
 assert sha(PARENT)=='5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7'
 receipt={'status':'PREPARED_NOT_LAUNCHED','classification':'OFFLINE_DIAGNOSTIC_NOT_CAMPAIGN','inventory_sha256':a.inventory_sha256,'build_result_sha256':a.build_result_sha256,'followup_inventory_sha256':a.followup_inventory_sha256,'followup_manifest_sha256':a.followup_manifest_sha256,'binary_sha256':B['sha256'],'diagnostic_manifest_sha256':sha(manifest),'disk_free_before_bytes':free,'disk_free_after_bytes':shutil.disk_usage(ROOT).free,'parent_unchanged':True,'storage_floor_guard':{'floor_bytes':FLOOR,'start_requires_bytes':FLOOR+1024*1024*1024,'cancel_below_bytes':FLOOR+512*1024*1024,'poll_ms':100,'process_group_owned_by_storage_guard':True,'cancel_receipt':str(WORK/'storage-cancel-receipt.json')},'launch_argv':storage_argv,'inner_qmp_guard_argv':guardargv,'network':'none','guard_seconds':1800,'source_files':[{'path':str(p.relative_to(ROOT)),'sha256':sha(p)} for p in [guest,storage_guard,tools/'launch_pressure.sh',tools/'vm_guard.py',seed/'user-data',seed/'meta-data',wrapper,WORK/'launch-guard.sh',WORK/'launch-storage-guard.sh',manifest,iso]],'limitation':'Linux x86 emulated guest with loopback mocks; no DataFusion workload, real AWS transfer, proof of fix, or full campaign qualification.'}
 write(WORK/'preparation.json',json.dumps(receipt,indent=2,sort_keys=True)+'\n');print(WORK)
if __name__=='__main__':main()
