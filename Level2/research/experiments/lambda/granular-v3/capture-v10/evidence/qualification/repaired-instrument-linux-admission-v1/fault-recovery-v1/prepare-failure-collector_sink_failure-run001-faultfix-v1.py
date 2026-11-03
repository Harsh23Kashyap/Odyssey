from pathlib import Path
import hashlib,json,shutil,subprocess,os,shlex,uuid

r=Path.cwd()
base=r/"evidence/qualification/repaired-instrument-warm-protocol-v2"
templates=base/"remaining-scenario-templates-v1/failure-collector_sink_failure"
bundle=Path.cwd()/"evidence/qualification/repaired-instrument-linux-admission-v1/fault-recovery-v1/input-bundle-faultfix-v1"
work=Path.cwd()/"evidence/qualification/repaired-instrument-linux-admission-v1/fault-recovery-v1/failure-collector_sink_failure-run001-work"
output=Path.cwd()/"evidence/qualification/repaired-instrument-linux-admission-v1/fault-recovery-v1/failure-collector_sink_failure-run001-output"

# This recipe deliberately refuses to reuse a preparation or result namespace.
assert not work.exists() and not work.is_symlink()
assert not output.exists() and not output.is_symlink()
assert shutil.disk_usage(r).free>=51539607552+3*1024**3
assert not any(Path(x.strip()).name.startswith("qemu-system")
               for x in subprocess.check_output(["/bin/ps","-axo","comm="],text=True).splitlines())

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

plan=json.loads((templates/"host-launch-plan.json").read_text())
assert sha(templates/"host-launch-plan.json")=="8d86d37fd14330b720846474470574b507f39dfeca21fb7d5f0611079232a7a5"
assert plan.get("scenario_id")=="failure-collector_sink_failure"
assert plan.get("scenario_jobs")==["failure-collector_sink_failure"]
assert plan.get("network")=="none"
assert plan.get("outer_guard_floor_bytes")==51539607552
assert plan.get("disk_preflight_floor_plus_bytes")==3*1024**3
assert plan.get("outer_guard_start_headroom_bytes")==1024**3
assert plan.get("outer_guard_stop_headroom_bytes")==512*1024**2
assert plan.get("vm_guard_seconds")==1800

template_hashes={
    "guest-run.sh": "fd16173f6918244e2c8274bc0f5065a5885c399ff07022e29f991f4f7595d06b",
    "host-launch-plan.json": "8d86d37fd14330b720846474470574b507f39dfeca21fb7d5f0611079232a7a5",
    "launch-host.sh": "3bc432c5b7f8267fdf8657dad1e5dfa6e9575ad9484630aa063a00ca8bf6cfaa",
    "make-seed-iso.sh": "4908999dd137e67ad216701c1178a292ab1b0f0a05ddec7fd277c2f0c42e3f06",
    "run_al2023_no_nic.sh": "f8119987b5ae5f02da76de7e3c0d2932abf518956073d3fe7281cc8684090655",
    "seed-user-data.yaml": "6d53ddd52865f654ed421623434f0e2b1a71c6bb5e55eca67b3183369884e0ae",
    "storage_guard.py": "333eef96e27a6ae910985cc45731e3034f8b765d47a0516081b337d433a55f32",
    "tools/copy_guest_inputs.py": "881071a7ad45d778b4fed8b25f057b13ddd4429ead84fdb4b858241bb002e0f0",
    "tools/verifiers/tools-manifest.json": "f710cf8989d066b41da31cfb78b5c1e9216b48f55d43ac07831276adaca1ebde",
    "tools/verifiers/verify_python_overlay.py": "9a8510e6a4139f54d70a56ee167a1bc72c1fcaa07fb4044bab2d6b753bda94d6",
    "tools/verifiers/verify_python_overlay_members.py": "6bdd3cdbfac0f30cd3c87a8ddd44a404d2d44521fae9ce1bc54551e336ed286c",
    "vm_guard.py": "f9e90f4c8cdfc035c4a10227dbd26f2a943fd71fe0757a6c403ef351c687d2f7"
}
for rel,expected in template_hashes.items():
    assert sha(templates/rel)==expected, "SCENARIO_TEMPLATE_HASH_MISMATCH:"+rel

parent=r/"evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2"
assert sha(parent)=="5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7"
assert sha(bundle/"input-manifest.json")=="867b2e6aab9df1205fbb0f9edaba358629f2ca8d40efa0e2888b727c848dea25"

work.mkdir()
output.mkdir()
tools=work/"tools"
tools.mkdir()
seed=work/"seed"
seed.mkdir()
for name in ("guest-run.sh","run_al2023_no_nic.sh","launch-host.sh","make-seed-iso.sh"):
    shutil.copyfile(templates/name,tools/name)
    (tools/name).chmod(0o700)
copyhelper=templates/"tools/copy_guest_inputs.py"
shutil.copyfile(copyhelper,tools/"copy_guest_inputs.py")
shutil.copytree(templates/"tools/verifiers",tools/"verifiers")
for row in json.loads((tools/"verifiers/tools-manifest.json").read_text())["files"]:
    assert sha(tools/"verifiers"/row["path"])==row["sha256"], "COPIED_VERIFIER_HASH_MISMATCH"
guards={
    "vm_guard.py":("evidence/qualification/memory-probe/full-system-x86-v1/vm_guard.py",
                   "f9e90f4c8cdfc035c4a10227dbd26f2a943fd71fe0757a6c403ef351c687d2f7"),
    "storage_guard.py":("evidence/qualification/warm-off-vm-preparer-v6/storage_guard.py",
                        "333eef96e27a6ae910985cc45731e3034f8b765d47a0516081b337d433a55f32"),
}
for name,(rel,digest) in guards.items():
    src=r/rel
    assert sha(src)==digest, "GUARD_SOURCE_HASH_MISMATCH:"+name
    assert sha(templates/name)==digest, "OFF_TEMPLATE_GUARD_HASH_MISMATCH:"+name
    shutil.copyfile(src,tools/name)

shutil.copyfile(templates/"seed-user-data.yaml",seed/"user-data")
(seed/"meta-data").write_text("instance-id: failure-collector_sink_failure-"+uuid.uuid4().hex+"\nlocal-hostname: al2023-warm-protocol\n")
env=dict(
    WORK=str(work),ROOT=str(r),PARENT_QCOW=str(parent),
    SEED_ISO=str(work/"seed.iso"),
    IMAGE_ROOT=str(r/"evidence/qualification/platform-group-allocation-v1/al2023-analysis/preflight-run009-work/input-images"),
    PYTHON_OVERLAY=str(r/"evidence/qualification/platform-group-allocation-v1/al2023-analysis/images/python312-overlay-run001"),
    CURRENT_CANDIDATE=str(bundle/"candidate"),CURRENT_INPUT=str(bundle),
    TOOLS=str(tools),OUTPUT=str(output),
    QMP_SOCKET="/tmp/edinburgh-qual-failurecollectorsinkfailure-"+uuid.uuid4().hex+".sock",
    SERIAL_LOG=str(work/"serial.log"),
)
subprocess.run(["bash",str(tools/"make-seed-iso.sh")],
               env={**os.environ,"SEED_DIR":str(seed),"SEED_ISO":env["SEED_ISO"]},check=True)
launch=work/"launch-reviewed.sh"
launch.write_text("#!/bin/bash\nset -Eeuo pipefail\numask 077\n"+
                  "\n".join("export "+k+"="+shlex.quote(v) for k,v in env.items())+
                  "\nexec bash "+shlex.quote(str(tools/"launch-host.sh"))+"\n")
launch.chmod(0o700)
files=[p for p in work.rglob("*") if p.is_file()]
receipt=dict(
    status="PREPARED_NOT_LAUNCHED",
    scenario="failure-collector_sink_failure",
    environment=env,
    parent_sha256=sha(parent),
    input_manifest_sha256=sha(bundle/"input-manifest.json"),
    fault_fixture_sha256="152287c6900f2f83cfe1113a3524a2895edfda0bc880a30f1d6a152e6d2338fc",
    fresh_process=True,
    template_plan=plan,
    files=[dict(path=str(p.relative_to(work)),bytes=p.stat().st_size,sha256=sha(p)) for p in files],
)
(work/"preparation-receipt.json").write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
print("FAILURE_COLLECTOR_SINK_FAILURE_PREPARED_NOT_LAUNCHED")
