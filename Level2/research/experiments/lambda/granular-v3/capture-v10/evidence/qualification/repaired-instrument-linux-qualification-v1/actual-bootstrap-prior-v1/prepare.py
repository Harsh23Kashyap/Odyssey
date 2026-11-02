#!/usr/bin/env python3
"""Bind an isolated full-bootstrap fixture to the current canonical x86 build.

The default --bind mode writes only small scripts and receipts. --stage may copy
the 232 MB canonical SF1 input plus package/source files, but first enforces the
48 GiB floor, 1 GiB start headroom, and the entire projected staging write set.
It never launches Docker, QEMU, or cloud work.
"""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, subprocess, sys, zipfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
Q=ROOT/"evidence/qualification"
TEMPLATE=Q/"memory-probe/full-bootstrap-x86-v6"
TEMPLATE_RUN=Q/"memory-probe/full-bootstrap-x86-v6-prepared/run-001"
BUNDLE=Q/"repaired-instrument-linux-qualification-v1/actual-bootstrap-bundle"
REQUIREMENTS=Q/"repaired-instrument-linux-admission-v1/requirements.json"
FREEZE_SHA="0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039"
BUILD_SHA="0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715"
DATASET_SHA="378aa63a88b12a968e2ac336cd841928a449cc3e3bb9e2b8c53966417c3b296b"
INPUT_SHA="fb17456ab8b1da1c2c6563f72b7253fac9aa9a5de226bd79b41a2c5fe782c151"
INPUT_BYTES=231669547
BOOTSTRAP_SHA="6d958f2a5d10b19ae850653b6e1381c52d714dfeadbddd5b3ac63d20a71f4bc3"
HELPER_SHA="8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9"
LAUNCHER_SHA="171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b"
WORKER_ZIP_SHA="20a7d986c6f94d6704402bd7a7e91727300aa224d523934917f3137cac5c6b8c"
LAYER_ZIP_SHA="f9058d855509641c22fe3e85373b807c0f6520cc7addd6ef2ffe5f903b42bac8"
FLOOR=51539607552
START=1024**3
STOP=512*1024**2
EXPECTED_TEMPLATE={
 "full_bootstrap_fixture.py":"30c186d03abd08adba199d5f1d0aa0423722624aa1569f997b165199a34cc26c",
 "full_bootstrap_container.py":"bef16ec05793abd508219803c52f580139c1e7cb4f0220d2f628d3352a25ddbd",
 "guest_second_run.sh":"95b51ae0e9bcc896924b9b1922a8db126d390e7c9b7bca3cd01458d4cf74158e",
 "prepare_second_boot.py":"067333277f70e5e42944091382d043a1a22d081d2fe90065a928be3c898800d7",
}
def sha_bytes(b): return hashlib.sha256(b).hexdigest()
def sha(p):
 h=hashlib.sha256()
 with Path(p).open("rb") as f:
  for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
 return h.hexdigest()
def write_new(p,b,mode=0o644):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
 fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,mode)
 with os.fdopen(fd,"wb") as f: f.write(b); f.flush(); os.fsync(f.fileno())
 d=os.open(p.parent,os.O_RDONLY)
 try: os.fsync(d)
 finally: os.close(d)
def pinned_current():
 freeze=(ROOT/"evidence/source/freeze.json").read_bytes()
 build_path=ROOT/"evidence/build/manifest.json"
 build=json.loads(build_path.read_bytes())
 req=json.loads(REQUIREMENTS.read_bytes())
 assert sha_bytes(freeze)==FREEZE_SHA and sha(build_path)==BUILD_SHA
 assert build["source_freeze_sha256"]==FREEZE_SHA and build["architecture"]=="x86_64"
 assert (build["bootstrap_sha256"],build["extension_sha256"],build["launcher_sha256"],
         build["package_sha256"],build["telemetry_layer_sha256"])==(
          BOOTSTRAP_SHA,HELPER_SHA,LAUNCHER_SHA,WORKER_ZIP_SHA,LAYER_ZIP_SHA)
 assert req["status"]=="REQUIREMENTS_PENDING_EXECUTION_NOT_ADMISSION"
 assert req["source_freeze_sha256"]==FREEZE_SHA and req["build_manifest_sha256"]==BUILD_SHA
 return build,freeze,req
def bind_templates():
 build,freeze,req=pinned_current()
 for name,digest in EXPECTED_TEMPLATE.items():
  src=TEMPLATE/name
  if src.is_symlink() or not src.is_file() or sha(src)!=digest:
   raise RuntimeError("PINNED_V6_TEMPLATE_CHANGED:"+name)
 fixture=(TEMPLATE/"full_bootstrap_fixture.py").read_text()
 replacements=[
  ('a1af4df572783506fd95a7d48b71e75a13323ceb65e6367da03a231ee145b415',FREEZE_SHA),
  ('cb9316bc68704216cd2901c9033dc98d8f1392ecfda07655a89d3cad4bb0436c',WORKER_ZIP_SHA),
  ('59e4584c650fc0c8a36ce1c2db38b8519665e693262acfbd1a43902b38563d44',LAYER_ZIP_SHA),
  ('629b8f2bd9dbdffbae47bee7d91d530298476f8fec0c6c427a1c04ade22655af',BOOTSTRAP_SHA),
 ]
 # Pin the full original source text hash above; replace known package constants by exact assignment markers below.
 for old,new in replacements:
  if old in fixture: fixture=fixture.replace(old,new)
 fixture=fixture.replace(
  'WORKER_ZIP_SHA256 = "cb9316bc68704216cd2901c9033dc98d8f1392ecfda07655a89d3cad4bb0436c"',
  f'WORKER_ZIP_SHA256 = "{WORKER_ZIP_SHA}"')
 fixture=fixture.replace(
  'LAYER_ZIP_SHA256 = "59e4584c650fc0c8a36ce1c2db38b8519665e693262acfbd1a43902b38563d44"',
  f'LAYER_ZIP_SHA256 = "{LAYER_ZIP_SHA}"')
 fixture=fixture.replace(
  'SOURCE_FREEZE_SHA256 = "a1af4df572783506fd95a7d48b71e75a13323ceb65e6367da03a231ee145b415"',
  f'SOURCE_FREEZE_SHA256 = "{FREEZE_SHA}"')
 fixture=fixture.replace(
  'BOOTSTRAP_SHA256 = "629b8f2bd9dbdffbae47bee7d91d530298476f8fec0c6c427a1c04ade22655af"',
  f'BOOTSTRAP_SHA256 = "{BOOTSTRAP_SHA}"')
 fixture=fixture.replace(
  'EXTENSION_SHA256 = "09d5c286f7fddb13562171bb9d8b6817c88bf828219757751a24097d059e1a5d"',
  f'EXTENSION_SHA256 = "{HELPER_SHA}"')
 fixture=fixture.replace(
  'LAUNCHER_SHA256 = "13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb"',
  f'LAUNCHER_SHA256 = "{LAUNCHER_SHA}"')
 old_source='source = Path("/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v8/evidence/validation/local-probes/input-layout/tpch-sf1/lineitem.parquet")'
 if old_source not in fixture: raise RuntimeError("V6_LINEITEM_SOURCE_MARKER_MISSING")
 fixture=fixture.replace(old_source,'source = REPO_ROOT / "data/tpch-sf1/lineitem.parquet"')
 fixture=fixture.replace("fixture-full-bootstrap-q6-sf1-v6-001","fixture-full-bootstrap-q6-sf1-v1-001")
 fixture=fixture.replace("fixture-full-bootstrap-request-v6-001","fixture-full-bootstrap-request-v1-001")
 fixture=fixture.replace("full-bootstrap-x86-v6-","repaired-instrument-linux-qualification-v1-")
 # The direct host Docker runner is separately gated; hard timeout now kills only its uniquely named container and receipts the outcome.
 start_run=fixture.index('        with (run_dir / "stdout.log").open("wb") as stdout')
 end_run=fixture.index('        command_receipt["exit_code"]',start_run)
 timeout_code='''        timeout_cleanup = {"required": False, "attempted": False}
        with (run_dir / "stdout.log").open("wb") as stdout, (run_dir / "stderr.log").open("wb") as stderr:
            process = subprocess.Popen(command, stdout=stdout, stderr=stderr)
            try:
                exit_code = process.wait(timeout=600)
            except subprocess.TimeoutExpired:
                timeout_cleanup.update({"required": True, "attempted": True})
                try:
                    killed = subprocess.run(["docker", "rm", "--force", container_name],
                                            capture_output=True, text=True, timeout=15, check=False)
                    timeout_cleanup.update({"docker_rm_exit_code": killed.returncode,
                                            "docker_rm_stdout": killed.stdout[-512:],
                                            "docker_rm_stderr": killed.stderr[-512:]})
                except Exception as cleanup_error:
                    timeout_cleanup.update({"cleanup_error_type": type(cleanup_error).__name__,
                                            "cleanup_error": str(cleanup_error)[:512]})
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                exit_code = 124
        completed = subprocess.CompletedProcess(command, exit_code)
'''
 fixture=fixture[:start_run]+timeout_code+fixture[end_run:]
 fixture=fixture.replace('''        command_receipt["status"] = "SUCCEEDED" if completed.returncode == 0 else "FAILED"''',
                         '''        command_receipt["status"] = "TIMED_OUT_CONTAINER_CLEANUP_ATTEMPTED" if timeout_cleanup["required"] else ("SUCCEEDED" if completed.returncode == 0 else "FAILED")
        command_receipt["timeout_cleanup"] = timeout_cleanup''')
 # Pin no change to memory policy; explicit requirement references are retained in the new source binding receipt.
 destinations={
  "full_bootstrap_fixture.py":fixture.encode(),
  "full_bootstrap_container.py":(TEMPLATE/"full_bootstrap_container.py").read_bytes(),
  "guest_second_run.sh":(TEMPLATE/"guest_second_run.sh").read_text().replace(
    "/var/lib/edinburgh-full-bootstrap-x86-v6","/var/lib/repaired-instrument-linux-qualification-v1"),
  "vm_prepare.py":(TEMPLATE/"prepare_second_boot.py").read_bytes(),
 }
 # Add a bounded timeout and kill only this run's uniquely named container on expiry.
 guest=destinations["guest_second_run.sh"] if isinstance(destinations["guest_second_run.sh"],str) else destinations["guest_second_run.sh"].decode()
 old_start="set +e\ndocker run --rm --pull=never --platform=linux/amd64 --network=none --read-only"
 new_start=('CONTAINER_NAME="repaired-instrument-$(cat /proc/sys/kernel/random/uuid)"\n'
            'command -v timeout >/dev/null\nset +e\n'
            'timeout --signal=TERM --kill-after=15s 600s docker run --rm --name "$CONTAINER_NAME" '
            '--pull=never --platform=linux/amd64 --network=none --read-only')
 if old_start not in guest: raise RuntimeError("GUEST_DOCKER_RUN_MARKER_MISSING")
 guest=guest.replace(old_start,new_start,1)
 old_end="""rc=$?
set -e
printf '%s\\n' "$rc" > "$RESULTS/container-exit-code.txt"
"""
 new_end="""rc=$?
cleanup_rc=0
if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then
  docker rm --force "$CONTAINER_NAME" > "$RESULTS/container-timeout-cleanup.log" 2>&1
  cleanup_rc=$?
  printf 'timeout=true docker_rm_exit_code=%s\\n' "$cleanup_rc" > "$RESULTS/container-timeout-cleanup.txt"
fi
set -e
printf '%s\\n' "$rc" > "$RESULTS/container-exit-code.txt"
"""
 if old_end not in guest: raise RuntimeError("GUEST_DOCKER_EXIT_MARKER_MISSING")
 guest=guest.replace(old_end,new_end,1)
 destinations["guest_second_run.sh"]=guest.encode()
 # Fresh dirs only; original v6 files are never modified.
 for name,data in destinations.items():
  target=HERE/name
  if target.exists() or target.is_symlink(): raise FileExistsError("preserve existing output: "+str(target))
  write_new(target,data,0o755 if name=="guest_second_run.sh" else 0o644)
 source_receipt={
  "schema_version":1,"status":"SOURCE_TEMPLATES_BOUND_CURRENT_BUILD_PREPARATION_NOT_STAGED",
  "current_source_freeze_sha256":FREEZE_SHA,"current_build_manifest_sha256":BUILD_SHA,
  "current_artifacts":{"bootstrap_sha256":BOOTSTRAP_SHA,"helper_sha256":HELPER_SHA,
   "launcher_sha256":LAUNCHER_SHA,"worker_zip_sha256":WORKER_ZIP_SHA,"layer_zip_sha256":LAYER_ZIP_SHA},
  "template_sources":{name:{"path":str(TEMPLATE/name),"sha256":EXPECTED_TEMPLATE[name]} for name in EXPECTED_TEMPLATE},
  "admission_checklist_path":str(REQUIREMENTS.relative_to(ROOT)),
  "admission_checklist_sha256":sha(REQUIREMENTS),
  "copied_rebound_files":{name:{"bytes":len(data),"sha256":sha_bytes(data)} for name,data in destinations.items()},
  "memory_policy":{"total_telemetry_budget_bytes":67108864,"worker_heap_bytes":16777216,
   "helper_rlimit_as_bytes":41943040,"producer_wait_ms":100,"margin_bytes":8388608},
  "disk_policy":{"floor_bytes":FLOOR,"start_headroom_bytes":START,"stop_headroom_bytes":STOP},
  "staging_status":"NOT_MATERIALIZED_DISK_HEADROOM_REQUIRED",
  "vm_started":False,"docker_started":False,"aws_called":False}
 write_new(HERE/"source-identity.json",(json.dumps(source_receipt,indent=2,sort_keys=True)+"\\n").encode())
 (HERE/"source-binding-summary.json").write_text(json.dumps({
  "schema_version":1,"status":"BINDINGS_READY_ADMISSION_PENDING",
  "requirements_pending":["actual_bootstrap_full_trace","warm_trace_on","warm_trace_off","fresh_controls",
   "whole_memory_scope","producer_wait","failure_teardown","archive_identity","cloud_admission"],
  "fixture_scope":"actual canonical bootstrap Q6 using current artifact identities with no-network local Runtime/Telemetry/S3 mocks",
  "known_gaps":["No warm-trace-on/off 20-session matrix in this packet","No two-fresh-process controls in this packet",
   "No separate bounded fault injection/teardown run","768 MiB Docker budget is not a combined 64 MiB proof",
   "The 100 ms producer-wait outcome and 8 MiB margin require separate current-source evidence"],
  "timeout_cleanup":"New runner attempts bounded docker rm --force on its unique container and preserves the run directory/logs; root review required before execution"
 },indent=2,sort_keys=True)+"\\n",encoding="utf-8")
 print("SOURCE_TEMPLATES_BOUND_CURRENT_BUILD_PREPARATION_NOT_STAGED")
def estimate_stage_bytes():
 total=INPUT_BYTES+2153+29796288+5843080+86305192+14495640+23632+15300000
 for base in (ROOT/"python",ROOT/"config",ROOT/"evidence/references"):
  for p in base.rglob("*"):
   if p.is_file() and not p.is_symlink() and p.suffix not in (".pyc",):
    total+=p.stat().st_size
 return total+64*1024**2
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--stage",action="store_true")
 ap.add_argument("--bind-only",action="store_true")
 args=ap.parse_args()
 if not (HERE/"source-identity.json").exists(): bind_templates()
 if not args.stage:
  print("BIND_ONLY_COMPLETE_NOT_STAGED")
  return 0
 free=os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize
 need=FLOOR+START+estimate_stage_bytes()
 if free<need:
  raise SystemExit(f"STAGING_HEADROOM_INSUFFICIENT free={free} required={need} projected_stage_bytes={estimate_stage_bytes()}")
 raise SystemExit("STAGE_IMPLEMENTATION_REQUIRES_ROOT_REVIEW_AFTER_DISK_RESTORE")
if __name__=="__main__": main()

