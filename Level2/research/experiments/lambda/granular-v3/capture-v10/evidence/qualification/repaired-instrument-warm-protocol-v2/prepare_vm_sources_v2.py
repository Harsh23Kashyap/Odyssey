#!/usr/bin/env python3
"""Generate bounded no-NIC AL2023 VM seed and host launch scripts; do not run them."""
from pathlib import Path
import argparse,json,shutil,hashlib
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'repaired-instrument-warm-protocol-v1'))
import prepare_guest as binding
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
V6=ROOT/'evidence/qualification/warm-off-vm-preparer-v6/warm-off-run004-diagnostic/tools'
OVERLAY_VERIFIER_SOURCE=ROOT/'evidence/qualification/main-fetch-warm-fixture-v2/guest-run-r2/tools/verify_python_overlay.py'
MEMBER_VERIFIER_SOURCE=HERE/'source/verify_python_overlay_members.py'
EXPECTED_OVERLAY_VERIFIER_SHA256='9a8510e6a4139f54d70a56ee167a1bc72c1fcaa07fb4044bab2d6b753bda94d6'
EXPECTED_MEMBER_VERIFIER_SHA256='6bdd3cdbfac0f30cd3c87a8ddd44a404d2d44521fae9ce1bc54551e336ed286c'
def file_sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def overlay_tools_manifest():
 if file_sha(OVERLAY_VERIFIER_SOURCE)!=EXPECTED_OVERLAY_VERIFIER_SHA256:raise ValueError('PINNED_EXISTING_OVERLAY_VERIFIER_CHANGED')
 if file_sha(MEMBER_VERIFIER_SOURCE)!=EXPECTED_MEMBER_VERIFIER_SHA256:raise ValueError('PINNED_DERIVED_MEMBER_VERIFIER_CHANGED')
 return {'status':'OVERLAY_VERIFIERS_PINNED','overlay_manifest_sha256':binding.EXPECTED['overlay'],
  'files':[{'path':'verify_python_overlay.py','sha256':EXPECTED_OVERLAY_VERIFIER_SHA256,'source_path':str(OVERLAY_VERIFIER_SOURCE.relative_to(ROOT)),'role':'verified-overlay-runtime-and-module-smoke'},
   {'path':'verify_python_overlay_members.py','sha256':EXPECTED_MEMBER_VERIFIER_SHA256,'source_path':str(MEMBER_VERIFIER_SOURCE.relative_to(ROOT)),'derived_from_sha256':EXPECTED_OVERLAY_VERIFIER_SHA256,'role':'trusted-outer-system-python-member-verification'}]}
def write_overlay_tools(out):
 manifest=overlay_tools_manifest();td=out/'tools';td.mkdir()
 shutil.copyfile(OVERLAY_VERIFIER_SOURCE,td/'verify_python_overlay.py')
 shutil.copyfile(MEMBER_VERIFIER_SOURCE,td/'verify_python_overlay_members.py')
 (td/'tools-manifest.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
 return manifest
def render_seed(scenario):
 if scenario not in {j["id"] for j in binding.build_plan()["matrix"]}: raise ValueError("unknown scenario")
 return f"""#cloud-config
runcmd:
  - [ bash, -ec, "test -e /var/lib/edinburgh-x86-qualification/test-done" ]
  - [ bash, -ec, "mkdir -p /mnt/qual-images /mnt/qual-overlay /mnt/qual-candidate /mnt/qual-tools /mnt/qual-output /mnt/qual-input && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-images /mnt/qual-images && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-overlay /mnt/qual-overlay && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-candidate /mnt/qual-candidate && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-diagnostic /mnt/qual-input && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-tools /mnt/qual-tools && mount -t 9p -o trans=virtio,version=9p2000.L qual-output /mnt/qual-output && exec env SCENARIO_ID={scenario} bash /mnt/qual-tools/guest-run.sh"]
power_state:
  mode: poweroff
  message: warm protocol scenario finished
  timeout: 30
  condition: true
"""
def render_guest_run():
 return """#!/bin/bash
set -Eeuo pipefail
umask 077
SCENARIO_ID=${SCENARIO_ID:?scenario id required}
case "$SCENARIO_ID" in on-warm20|off-warm20|on-fresh1|on-fresh2|off-fresh1|off-fresh2|failure-trace_cap|failure-collector_sink_failure) ;; *) echo invalid scenario >&2; exit 2;; esac
IMAGE=/mnt/qual-images/provided-al2023-linux-amd64-v1.tar
OVERLAY=/mnt/qual-overlay
CANDIDATE=/mnt/qual-candidate
INPUT=/mnt/qual-input
RESULTS=/mnt/qual-output
TOOLS=/mnt/qual-tools
SYSTEM_PYTHON=/usr/bin/python3
TLS_WORK=/var/tmp/warm-protocol-$SCENARIO_ID-tls
test ! -e "$TLS_WORK"
mkdir -m 0700 "$TLS_WORK"
OPENSSL=$(command -v openssl)
"$OPENSSL" version > "$RESULTS/outer-openssl-version.txt"
"$OPENSSL" req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=127.0.0.1 -addext subjectAltName=IP:127.0.0.1,DNS:localhost -addext basicConstraints=critical,CA:FALSE -addext extendedKeyUsage=serverAuth -keyout "$TLS_WORK/server-key.pem" -out "$TLS_WORK/server-cert.pem" > "$RESULTS/tls-generation.stdout.log" 2> "$RESULTS/tls-generation.stderr.log"
"$OPENSSL" x509 -in "$TLS_WORK/server-cert.pem" -noout -text > "$RESULTS/tls-certificate-inspection.txt"
grep -Fq 'Public-Key: (2048 bit)' "$RESULTS/tls-certificate-inspection.txt"
grep -Fq 'IP Address:127.0.0.1' "$RESULTS/tls-certificate-inspection.txt"
grep -Fq 'DNS:localhost' "$RESULTS/tls-certificate-inspection.txt"
grep -Fq 'CA:FALSE' "$RESULTS/tls-certificate-inspection.txt"
grep -Fq 'TLS Web Server Authentication' "$RESULTS/tls-certificate-inspection.txt"
python3 - "$TLS_WORK/server-cert.pem" "$TLS_WORK/server-key.pem" "$TLS_WORK/openssl-setup.json" <<'PYTLS'
import hashlib,json,pathlib,sys
cert,key,out=map(pathlib.Path,sys.argv[1:])
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
out.write_text(json.dumps({'status':'OUTER_GUEST_OPENSSL_TLS_ASSETS_READY','public_certificate_sha256':sha(cert),'test_private_key_sha256':sha(key),'private_key_archived':False},sort_keys=True)+'\\n')
PYTLS
test "$(sha256sum "$IMAGE" | awk '{print $1}')" = 36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091
test "$(sha256sum "$OVERLAY/overlay-files.sha256.json" | awk '{print $1}')" = 44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04
test -x "$SYSTEM_PYTHON"
test "$(sha256sum "$TOOLS/verify_python_overlay.py" | awk '{print $1}')" = 9a8510e6a4139f54d70a56ee167a1bc72c1fcaa07fb4044bab2d6b753bda94d6
test "$(sha256sum "$TOOLS/verify_python_overlay_members.py" | awk '{print $1}')" = 6bdd3cdbfac0f30cd3c87a8ddd44a404d2d44521fae9ce1bc54551e336ed286c
"$SYSTEM_PYTHON" "$TOOLS/verify_python_overlay_members.py" --root "$OVERLAY" --output "$RESULTS/overlay-member-verification.json" > "$RESULTS/overlay-member-verification.stdout.log" 2> "$RESULTS/overlay-member-verification.stderr.log"
test -s "$RESULTS/overlay-member-verification.json"
docker load --input "$IMAGE" > "$RESULTS/docker-load.stdout.log" 2> "$RESULTS/docker-load.stderr.log"
IMAGE_ID=$(sed -n 's/^Loaded image ID: //p' "$RESULTS/docker-load.stdout.log" | tail -1)
test "$IMAGE_ID" = sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa
printf '%s' '["/var/lang/bin/python3.12","/qualification/pressure_fixture.py","--binary","/candidate/telemetry-extension/bootstrap","--probe-binary","/qualification/probe/bootstrap","--supplemental-probe-source","/qualification/source/warm_protocol_probe.rs","--source-root","/qualification/source-root","--binding-plan","/qualification/current-binding-plan-v6.json","--launcher-binary","/candidate/telemetry-limit-launcher"]' > "$RESULTS/base-command.json"
docker run --rm --pull=never --platform=linux/amd64 --network=none --read-only --memory=192m --memory-swap=192m --cpus=2 --pids-limit=96 --cap-drop=ALL --security-opt=no-new-privileges --add-host=sandbox.localdomain:127.0.0.1 --tmpfs /tmp:rw,nosuid,nodev,size=96m --mount "type=bind,src=$OVERLAY,dst=/var/lang,readonly" --mount "type=bind,src=$CANDIDATE,dst=/candidate,readonly" --mount "type=bind,src=$CANDIDATE/telemetry-extension/bootstrap,dst=/opt/granular-telemetry/telemetry-extension,readonly" --mount "type=bind,src=$INPUT,dst=/qualification,readonly" --mount "type=bind,src=$TOOLS,dst=/tools,readonly" --mount "type=bind,src=$TLS_WORK,dst=/fixture-tls,readonly" --mount "type=bind,src=$RESULTS,dst=/output" --mount "type=bind,src=$RESULTS,dst=/output-root" --env QUALIFICATION_TLS_CERTIFICATE=/fixture-tls/server-cert.pem --env QUALIFICATION_TLS_PRIVATE_KEY=/fixture-tls/server-key.pem --env QUALIFICATION_TLS_SETUP_RECEIPT=/fixture-tls/openssl-setup.json --env QUALIFICATION_DEFAULT_CA_BUNDLE=/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem --env PYTHONHOME=/var/lang --env LD_LIBRARY_PATH=/var/lang/lib --env PYTHONPATH=/qualification/source-root/python --env SCENARIO_ID="$SCENARIO_ID" --entrypoint /bin/sh "$IMAGE_ID" -euc 'python=/var/lang/bin/python3.12; "$python" /qualification/verify_input_bundle.py /qualification; cat /etc/os-release > /output/container-os-release.txt; "$python" -c "import platform;print(platform.platform());print(platform.libc_ver())" > /output/runtime-os.txt; ldd /candidate/telemetry-extension/bootstrap > /output/helper-ldd.txt 2>&1; test -s /output/overlay-member-verification.json; "$python" /tools/verify_python_overlay.py; cp /output-root/python-runtime-probe.json /output/python-runtime-probe-from-verified-overlay.json; "$python" /qualification/run_matrix.py --command-json /output/base-command.json --output-root /output/scenario --scenario-id "$SCENARIO_ID"'
"""
def render_host_launch():
 return """#!/bin/bash
set -Eeuo pipefail
umask 077
export PATH=/opt/homebrew/bin:/usr/bin:/bin
WORK=${WORK:?private per-scenario workdir}
ROOT=${ROOT:?capture-v10 root}
PARENT=${PARENT_QCOW:?pinned Linux ancestor}
SEED=${SEED_ISO:?generated cloud-init seed}
IMAGE=${IMAGE_ROOT:?pinned AL2023 image directory}
OVERLAY=${PYTHON_OVERLAY:?pinned Python 3.12 overlay}
CANDIDATE=${CURRENT_CANDIDATE:?staged current helper/launcher}
INPUT=${CURRENT_INPUT:?staged current protocol fixture and frozen sources}
TOOLS=${TOOLS:?reviewed launch tools}
OUTPUT=${OUTPUT:?unique output directory}
QMP=${QMP_SOCKET:?unique QMP socket}
SERIAL=${SERIAL_LOG:?unique serial log}
test -d "$WORK" && test -d "$IMAGE" && test -d "$OVERLAY" && test -d "$CANDIDATE" && test -d "$INPUT" && test -d "$TOOLS" && test -d "$OUTPUT"
python3 - "$ROOT" "$WORK" "$OUTPUT" <<'PYFS'
import os,pathlib,sys
root=pathlib.Path(sys.argv[1]).resolve(strict=True)
for raw in sys.argv[2:]:
 p=pathlib.Path(raw).resolve(strict=True)
 if root not in p.parents or os.stat(p).st_dev!=os.stat(root).st_dev: raise SystemExit("work/output must be under root on same guarded filesystem")
PYFS
free=$(python3 -c 'import shutil,sys;print(shutil.disk_usage(sys.argv[1]).free)' "$ROOT")
test "$free" -ge $((51539607552 + 3*1024*1024*1024))
test "$(shasum -a 256 "$PARENT" | awk '{print $1}')" = 5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7
test ! -e "$WORK/private-child.qcow2"
printf '%s
' "$QMP" > "$WORK/qmp-path.txt"
qemu-img create -f qcow2 -F qcow2 -b "$PARENT" "$WORK/private-child.qcow2" 16G
set +e
python3 "$TOOLS/storage_guard.py" --work "$WORK" --root "$ROOT" --floor-bytes 51539607552 --start-headroom-bytes 1073741824 --stop-headroom-bytes 536870912 --poll-ms 100 --receipt "$WORK/storage-guard-receipt.json" --cancel-receipt "$WORK/storage-cancel-receipt.json" --stdout "$WORK/storage-guard.stdout.log" --stderr "$WORK/storage-guard.stderr.log" -- /usr/bin/caffeinate -i python3 "$TOOLS/vm_guard.py" --phase repaired-instrument-warm-protocol --work "$WORK" --max-seconds 1800 --qmp-path-file "$WORK/qmp-path.txt" -- bash "$TOOLS/run_al2023_no_nic.sh" "$WORK/private-child.qcow2" "$SEED" "$IMAGE" "$OVERLAY" "$CANDIDATE" "$INPUT" "$TOOLS" "$OUTPUT" "$QMP" "$SERIAL"
status=$?
if ! shasum -a 256 "$PARENT" | awk '{exit !($1=="5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7")}'; then exit 91; fi
exit "$status"
"""
def render_iso_script():
 return '''#!/bin/bash\nset -Eeuo pipefail\nSEED_DIR=${SEED_DIR:?cloud-init seed directory}\nSEED_ISO=${SEED_ISO:?output seed ISO}\ntest -f \"$SEED_DIR/user-data\" && test -f \"$SEED_DIR/meta-data\"\ntest ! -e \"$SEED_ISO\"\n/usr/bin/hdiutil makehybrid -o \"$SEED_ISO\" -iso -joliet -default-volume-name CIDATA \"$SEED_DIR\"\n/usr/bin/shasum -a 256 \"$SEED_ISO\" > \"$SEED_ISO.sha256\"\n'''
def render_run_vm(): return (V6/'run_al2023_no_nic.sh').read_text()
def render_host_plan(scenario):
 tools=overlay_tools_manifest()
 return {'status':'SCRIPTS_GENERATED_NOT_STAGED_NOT_LAUNCHED','network':'none','scenario_id':scenario,
  'overlay_verifiers':tools,'scenario_jobs':[scenario],'disk_preflight_floor_plus_bytes':3*1024**3,'outer_guard_floor_bytes':51539607552,'outer_guard_start_headroom_bytes':1024**3,'outer_guard_stop_headroom_bytes':512*1024**2,'vm_guard_seconds':1800,'image_sha256':binding.EXPECTED['al2023'],'overlay_sha256':binding.EXPECTED['overlay'],'runtime_image':'pinned AL2023 image plus pinned Python 3.12 overlay'}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',type=Path,default=HERE/'vm-source-templates-v1');ap.add_argument('--scenario-id',required=True,choices=[x['id'] for x in binding.build_plan()['matrix']]);a=ap.parse_args()
 if a.out.exists():raise SystemExit('refusing overwrite')
 a.out.mkdir(parents=True,mode=0o700)
 for name,data in {'seed-user-data.yaml':render_seed(a.scenario_id),'guest-run.sh':render_guest_run(),'run_al2023_no_nic.sh':render_run_vm(),'launch-host.sh':render_host_launch(),'make-seed-iso.sh':render_iso_script(),'meta-data':'instance-id: warm-protocol-'+a.scenario_id+'\nlocal-hostname: al2023-warm-protocol\n'}.items():
  p=a.out/name;p.write_text(data);p.chmod(0o755 if name.endswith('.sh') else 0o600)
 shutil.copyfile(ROOT/'evidence/qualification/warm-off-vm-preparer-v6/storage_guard.py',a.out/'storage_guard.py');shutil.copyfile(ROOT/'evidence/qualification/memory-probe/full-system-x86-v1/vm_guard.py',a.out/'vm_guard.py')
 write_overlay_tools(a.out)
 plan=render_host_plan(a.scenario_id);(a.out/'host-launch-plan.json').write_text(json.dumps(plan,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'status':plan['status'],'output':str(a.out)},sort_keys=True))
if __name__=='__main__':main()
