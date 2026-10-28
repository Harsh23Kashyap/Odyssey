#!/usr/bin/env python3
"""Prepare a fresh no-NIC AL2023 overlay and 9p inputs; never launch QEMU."""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, stat, subprocess, uuid, zipfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
CAPTURE=HERE.parents[2]
EXPECTED={
 'plan':'06beed1540d212f067ca3b0f8faec8b7ce6b92ffc799fe18e6971a983a3b4ad2',
 'runner':'5fed60db4b72a565b7a0fb4d537b607a808edc721c7461ca34326b27a4a6855d',
 'compat':'9489cef74201da19497a12c26b05b0a648e890bbeead7219291a8ce2117108ef',
 'source_manifest':'4e7b92ec8dc816613008daf1974e3e6b4888e90fc1b78fc3e18af58a789da35c',
 'package':'7a5b1e96463151f47b032975232bf8503f33c65dbebd2bf63c6c4da621a32268',
 'bootstrap':'bb479bb7f7371d1d66f43f899026e89e4c2cfded760811515bc19c7e43fd822f',
 'layer':'613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7',
 'launcher':'13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb',
 'extension':'197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219',
 'parent':'5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7',
 'image':'36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091',
 'image_id':'sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa',
 'guard':'f9e90f4c8cdfc035c4a10227dbd26f2a943fd71fe0757a6c403ef351c687d2f7',
}
MIN_FREE=48*1024**3

def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()

def regular(path):
 p=Path(path)
 if p.is_symlink() or not p.is_file():raise ValueError(f'REGULAR_FILE_REQUIRED:{p}')
 return p.resolve(strict=True)

def write_new(path,raw,mode=0o600):
 p=Path(path)
 with p.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
 p.chmod(mode)

def q(path):
 import shlex
 return shlex.quote(str(path))

def verify_source_closure(root):
 manifest=json.loads(regular(root/'SOURCE-CANDIDATE-MANIFEST.json').read_bytes())
 rows=manifest.get('files')
 if not isinstance(rows,list) or not rows or len(rows)>100000:raise ValueError('SOURCE_MANIFEST_FILE_SET')
 root=root.resolve(strict=True); seen=set()
 for row in rows:
  rel=row.get('path') if isinstance(row,dict) else None
  from pathlib import PurePosixPath
  relpath=PurePosixPath(rel) if isinstance(rel,str) else None
  if not relpath or relpath.is_absolute() or '..' in relpath.parts or rel in seen:raise ValueError('SOURCE_MANIFEST_UNSAFE_OR_DUPLICATE_PATH')
  seen.add(rel); probe=root
  for part in relpath.parts:
   probe=probe/part
   if probe.is_symlink():raise ValueError('SOURCE_MEMBER_SYMLINK:'+rel)
  path=probe.resolve(strict=True); path.relative_to(root)
  if not path.is_file() or path.stat().st_size!=row.get('bytes') or sha(path)!=row.get('sha256'):
   raise ValueError('SOURCE_MEMBER_HASH:'+rel)
 return len(rows)

def main():
 ap=argparse.ArgumentParser(description=__doc__)
 for name in ('source-root','package-root','plan','runner','compat-harness','parent-disk','parent-seal','host-guard','image-archive','work-dir','output-share'):
  ap.add_argument('--'+name,type=Path,required=True)
 a=ap.parse_args()
 source=Path(a.source_root).resolve(strict=True); package=Path(a.package_root).resolve(strict=True)
 plan_path=regular(a.plan); runner=regular(a.runner); compat=regular(a.compat_harness)
 parent=regular(a.parent_disk); seal=regular(a.parent_seal); guard=regular(a.host_guard); image=regular(a.image_archive)
 work=Path(a.work_dir).absolute(); output=Path(a.output_share).absolute()
 if sha(runner)!=EXPECTED['runner'] or not EXPECTED['runner']:
  raise ValueError('RUNNER_HASH_NOT_FROZEN')
 if sha(plan_path)!=EXPECTED['plan'] or sha(compat)!=EXPECTED['compat'] or sha(source/'SOURCE-CANDIDATE-MANIFEST.json')!=EXPECTED['source_manifest']:
  raise ValueError('FIXTURE_SOURCE_PLAN_OR_COMPAT_PIN')
 if sha(parent)!=EXPECTED['parent'] or sha(image)!=EXPECTED['image']:
  raise ValueError('PARENT_OR_AL2023_IMAGE_PIN')
 source_file_count=verify_source_closure(source)
 build_path=package/'build-manifest.json'; worker_zip=regular(package/'worker.zip'); layer_zip=regular(package/'telemetry-layer.zip')
 build=json.loads(regular(build_path).read_text()); plan=json.loads(plan_path.read_text())
 if sha(build_path)!=plan.get('output_build_manifest_sha256') or build.get('package_sha256')!=EXPECTED['package'] or sha(worker_zip)!=EXPECTED['package'] or sha(layer_zip)!=EXPECTED['layer']:
  raise ValueError('OUTPUT_PACKAGE_MANIFEST_PIN')
 if plan.get('status')!='PREPARED_NOT_EXECUTED' or plan.get('admission_eligible') is True:
  raise ValueError('PLAN_NOT_PREPARED_OR_SCOPE')
 seal_obj=json.loads(seal.read_text())
 if seal_obj.get('status')!='POWERED_OFF_AND_SEALED' or seal_obj.get('parent_disk_sha256')!=EXPECTED['parent'] or seal_obj.get('parent_disk_bytes')!=parent.stat().st_size:
  raise ValueError('SEALED_RUN003_PARENT_REQUIRED')
 if sha(guard)!=EXPECTED['guard'] or shutil.which('qemu-img') is None or shutil.which('hdiutil') is None or shutil.which('qemu-system-x86_64') is None:
  raise ValueError('HOST_QEMU_PREPARATION_TOOLS_MISSING')
 free=shutil.disk_usage(work.parent if work.parent.exists() else work.anchor).free
 if free<MIN_FREE:raise OSError('HOST_FREE_SPACE_BELOW_48_GIB')
 if work.exists() or work.is_symlink() or output.exists() or output.is_symlink():raise FileExistsError('WORK_AND_OUTPUT_MUST_BE_NEW')
 for p in (work,output):
  probe=p
  while probe!=probe.parent:
   if probe.is_symlink():raise ValueError('OUTPUT_PATH_HAS_SYMLINK_ANCESTOR')
   probe=probe.parent
  if any(p==protected or protected in p.parents or p in protected.parents for protected in (source,package,parent)):
   raise ValueError('OUTPUT_OVERLAPS_PINNED_INPUT')
 if work==output or work in output.parents or output in work.parents:raise ValueError('WORK_OUTPUT_OVERLAP')
 work.mkdir(parents=True,mode=0o700); output.mkdir(parents=True,mode=0o700)
 bins=work/'bin'; tools=work/'tools'; seed=work/'seed'; bins.mkdir();tools.mkdir();seed.mkdir()
 with zipfile.ZipFile(worker_zip) as z:
  if z.namelist()!=['bootstrap']:raise ValueError('WORKER_ZIP_MEMBER_SET')
  zi=z.getinfo('bootstrap'); mode=(zi.external_attr>>16)&0o777
  if not mode&0o111:raise ValueError('WORKER_BOOTSTRAP_NOT_EXECUTABLE')
  write_new(bins/'bootstrap',z.read(zi),0o755)
 with zipfile.ZipFile(layer_zip) as z:
  required={'extensions/granular-telemetry','granular-telemetry/telemetry-extension'}
  if not required.issubset(set(z.namelist())):raise ValueError('LAYER_REQUIRED_MEMBERS')
  for rel,dest in (('extensions/granular-telemetry','telemetry-limit-launcher'),('granular-telemetry/telemetry-extension','telemetry-extension')):
   zi=z.getinfo(rel); mode=(zi.external_attr>>16)&0o777
   if not mode&0o111:raise ValueError('LAYER_EXECUTABLE_MODE:'+rel)
   write_new(bins/dest,z.read(zi),0o755)
 for path, dest in ((runner,tools/'al2023_output_fixture_runner.py'),(plan_path,tools/'fixture-plan-r4.json'),(compat,tools/'full_bootstrap_container.py')):
  write_new(dest,path.read_bytes(),0o555 if dest.name.endswith('.py') else 0o444)
 verify_os='''from pathlib import Path\np=Path("/etc/os-release")\ns=p.read_text()\nvalues={}\nfor line in s.splitlines():\n if "=" in line:\n  k,v=line.split("=",1); values[k]=v.strip().strip("\\\"")\nassert values.get("ID")=="amzn" and values.get("VERSION_ID")=="2023", values\nPath("/output-root/os-release.txt").write_text(s)\n'''
 write_new(tools/'verify_os_release.py',verify_os.encode(),0o444)
 for name,path,expected in (('bootstrap',bins/'bootstrap',EXPECTED['bootstrap']),('telemetry-limit-launcher',bins/'telemetry-limit-launcher',EXPECTED['launcher']),('telemetry-extension',bins/'telemetry-extension',EXPECTED['extension'])):
  if sha(path)!=expected:raise ValueError('EXTRACTED_BINARY_HASH:'+name)
 run_id=uuid.uuid4().hex
 qmp=Path('/tmp')/f'edinburgh-qual-output-linux-{run_id}.sock'; qmp_file=work/'qmp-path.txt';write_new(qmp_file,(str(qmp)+'\n').encode())
 # Validate the generated name against the unchanged guard before launch.
 import importlib.util
 spec=importlib.util.spec_from_file_location('output_preparation_pinned_guard',guard)
 guard_module=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard_module)
 guard_module.qmp_socket_path(work.resolve(),qmp_file.resolve())
 guest_run=tools/'guest_output_fixture_run.sh'
 guest_script='''#!/bin/bash
set -Eeuo pipefail
umask 077
test "$(uname -m)" = x86_64
RESULTS=/mnt/qual-output
mkdir -m 0700 "$RESULTS/result"
exec >> "$RESULTS/guest-run.log" 2>&1
finish() { rc=$?; trap - EXIT; printf '%s\\n' "$rc" > "$RESULTS/guest-exit-code.txt"; (cd "$RESULTS" && find . -type f ! -name artifact-hashes.tsv -print0 | sort -z | xargs -0 sha256sum) > "$RESULTS/artifact-hashes.tsv"; sync; touch /var/lib/output-linux-fixture-done; systemctl poweroff; exit "$rc"; }
trap finish EXIT
IMAGE_ARCHIVE=/mnt/qual-images/provided-al2023-linux-amd64-v1.tar
echo '36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091  '"$IMAGE_ARCHIVE" | sha256sum -c -
docker load --input "$IMAGE_ARCHIVE" > "$RESULTS/docker-load.stdout.log" 2> "$RESULTS/docker-load.stderr.log"
IMAGE_ID=$(sed -n 's/^Loaded image ID: //p' "$RESULTS/docker-load.stdout.log" | tail -n 1)
test "$IMAGE_ID" = 'sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa'
docker image inspect "$IMAGE_ID" > "$RESULTS/docker-image-inspect.json"
python3 - "$RESULTS/docker-image-inspect.json" <<'PYVERIFY'
import json,sys
x=json.load(open(sys.argv[1]))
assert isinstance(x,list) and len(x)==1 and x[0].get('Id')=='sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa'
assert x[0].get('Architecture')=='amd64' and x[0].get('Os')=='linux'
PYVERIFY
set +e
docker run --rm --pull=never --platform=linux/amd64 --network=none --read-only \\
  --memory=2g --memory-swap=2g --cpus=2 --pids-limit=96 \\
  --cap-drop=ALL --security-opt=no-new-privileges --user 0:0 \\
  --tmpfs /tmp:rw,nosuid,nodev,size=1g \\
  --mount type=bind,src=/mnt/qual-source,dst=/sources,readonly \\
  --mount type=bind,src=/mnt/qual-tools,dst=/tools,readonly \\
  --mount type=bind,src=/mnt/qual-bin,dst=/fixture-bin,readonly \\
  --mount type=bind,src=/mnt/qual-bin/telemetry-extension,dst=/opt/granular-telemetry/telemetry-extension,readonly \\
  --mount type=bind,src="$RESULTS",dst=/output-root \\
  --entrypoint /bin/sh "$IMAGE_ID" -euc 'python3 /tools/verify_os_release.py; python3 /tools/al2023_output_fixture_runner.py --plan /tools/fixture-plan-r4.json --source-root /sources --compat-harness /tools/full_bootstrap_container.py --worker /fixture-bin/bootstrap --launcher /fixture-bin/telemetry-limit-launcher --extension /opt/granular-telemetry/telemetry-extension --output /output-root/result' \\
  > "$RESULTS/container.stdout.log" 2> "$RESULTS/container.stderr.log"
rc=$?
set -e
printf '%s\\n' "$rc" > "$RESULTS/container-exit-code.txt"
exit "$rc"
'''
 write_new(guest_run,guest_script.encode(),0o555)
 user_data='''#cloud-config
runcmd:
  - [ bash, -ec, "systemctl disable --now edinburgh-x86-qualification.service || true" ]
  - [ bash, -ec, "mkdir -p /mnt/qual-source /mnt/qual-tools /mnt/qual-bin /mnt/qual-images /mnt/qual-output && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-source /mnt/qual-source && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-tools /mnt/qual-tools && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-bin /mnt/qual-bin && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-images /mnt/qual-images && mount -t 9p -o trans=virtio,version=9p2000.L qual-output /mnt/qual-output && exec bash /mnt/qual-tools/guest_output_fixture_run.sh" ]
power_state:
  mode: poweroff
  message: output Linux fixture finished
  timeout: 30
  condition: true
'''
 write_new(seed/'user-data',user_data.encode()); write_new(seed/'meta-data',f'instance-id: output-linux-{run_id}\nlocal-hostname: output-linux-fixture\n'.encode())
 iso=work/'seed.iso'; subprocess.run(['hdiutil','makehybrid','-o',str(iso),'-iso','-joliet','-default-volume-name','CIDATA',str(seed)],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 overlay=work/'fresh-overlay.qcow2'; subprocess.run(['qemu-img','create','-f','qcow2','-F','qcow2','-b',str(parent),str(overlay),'16G'],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 qemu=work/'run-output-linux-no-nic.sh'
 def mount(src,tag,ro=True):return f"  -virtfs local,path={q(src)},mount_tag={tag},security_model=none{',readonly=on' if ro else ''} \\\n"
 qemu_script='#!/bin/bash\nset -euo pipefail\numask 077\nexec qemu-system-x86_64 \\\n  -machine q35 -accel tcg,thread=multi -cpu max -smp 2 -m 2G \\\n  -drive file='+q(overlay)+',if=virtio,format=qcow2 \\\n  -drive file='+q(iso)+',media=cdrom,readonly=on \\\n'+mount(source,'qual-source')+mount(tools,'qual-tools')+mount(bins,'qual-bin')+mount(image.parent,'qual-images')+mount(output,'qual-output',False)+f"  -nic none -nographic -monitor none -qmp unix:{q(qmp)},server=on,wait=off \\\n  -serial file:{q(work/'serial.log')}\n"
 write_new(qemu,qemu_script.encode(),0o555)
 guarded=work/'launch-through-guard.sh'
 guard_script=f'#!/bin/bash\nset -euo pipefail\nexec python3 {q(guard)} --phase output-linux-fixture --work {q(work)} --max-seconds 3600 --qmp-path-file {q(qmp_file)} -- {q(qemu)}\n'
 write_new(guarded,guard_script.encode(),0o555)
 free_after=shutil.disk_usage(work).free
 if free_after<MIN_FREE:raise OSError('HOST_FREE_SPACE_DROPPED_BELOW_48_GIB')
 manifest={'schema_version':1,'status':'PREPARED_NOT_LAUNCHED','scope':'LOCAL_ACTUAL_X86_64_AL2023_OUTPUT_WORKER_ONLY',
  'plan_sha256':sha(plan_path),'runner_sha256':sha(runner),'compat_harness_sha256':sha(compat),'source_manifest_sha256':sha(source/'SOURCE-CANDIDATE-MANIFEST.json'),
  'output_build_manifest_sha256':sha(build_path),'output_package_sha256':sha(worker_zip),'output_layer_sha256':sha(layer_zip),
  'worker_executable_sha256':sha(bins/'bootstrap'),'launcher_sha256':sha(bins/'telemetry-limit-launcher'),'helper_sha256':sha(bins/'telemetry-extension'),
  'parent_disk_sha256':sha(parent),'parent_seal_sha256':sha(seal),'al2023_image_archive_sha256':sha(image),
  'work_dir':str(work.resolve()),'output_share':str(output.resolve()),'overlay':{'path':str(overlay),'bytes':overlay.stat().st_size,'sha256':sha(overlay)},
  'seed_iso':{'path':str(iso),'bytes':iso.stat().st_size,'sha256':sha(iso)},'guest_argv':['bash',str(guest_run)],
  'generated_files':{str(p.relative_to(work)): {'bytes':p.stat().st_size,'sha256':sha(p)} for p in
      (guest_run,tools/'verify_os_release.py',seed/'user-data',seed/'meta-data',qemu,guarded,qmp_file)},
  'qemu_argv_script':str(qemu),'guarded_host_argv_script':str(guarded),'qmp_socket':str(qmp),
  'guest_limits':{'vcpus':2,'ram_bytes':2*1024**3,'nic':'none','emulator':'QEMU TCG','scope':'host fixture only; not Lambda memory/performance qualification'},
  'network':'no guest NIC; worker APIs and TLS mock bind guest loopback only','disk_free_after_prepare_bytes':free_after,
  'source_closure_file_count':source_file_count,'host_disk_floor_bytes':MIN_FREE,'qemu_started':False,'aws_or_lambda_invocation':False,
  'image_id_expected':EXPECTED['image_id'],'host_guard_sha256':EXPECTED['guard']}
 write_new(work/'preparation-manifest.json',(json.dumps(manifest,indent=2,sort_keys=True)+'\n').encode())
 print(json.dumps(manifest,indent=2,sort_keys=True))

if __name__=='__main__':main()
