"""Hosted x86 pressure adapter. No Lambda, AWS SDK, build or model execution."""
import argparse,hashlib,importlib.util,json,os,platform,shutil,subprocess,tarfile,time,zipfile,threading
from pathlib import Path
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
IMAGE="sha256:5f176494d138ca3d12cede890a65ea8f47fd6fcad536cb27ebb5378a588ac506"
CA_BUNDLE="/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem"
CA_SHA="9c927a9eefb9117fce0228bc5e4c859e9342ef9e6be8fd44246273c54ce69abb"
CA_BYTES=218374
PROBE_SHA="23692c3619d89c72dd0413a8aedf801c338bd60f0b62fd2e3a9f65a6b86984ee"
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(p):
 h=hashlib.sha256()
 with Path(p).open("rb") as f:
  for b in iter(lambda:f.read(1024**2),b""):h.update(b)
 return h.hexdigest()
def load(p):
 s=importlib.util.spec_from_file_location(p.stem,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def run_command(argv,timeout,**kw):
 return subprocess.run(argv,check=True,timeout=timeout,stdout=subprocess.PIPE,stderr=subprocess.PIPE,**kw)
def ca_preflight_command(image):
 # Validate the actual regular target, rather than test -f following a symlink.
 script='test -f "$1"; test ! -L "$1"; test "$(wc -c < "$1")" = "$2"; sha256sum "$1"'
 return ["sudo","-n","docker","run","--rm","--network=none","--read-only","--entrypoint","/bin/sh",image,"-euc",script,"ca-preflight",CA_BUNDLE,str(CA_BYTES)]
def verify_ca_bundle(image):
 ca_output=run_command(ca_preflight_command(image),20).stdout.decode().split()
 need(ca_output and ca_output[0]==CA_SHA,"PINNED_REGULAR_CA_BUNDLE_SHA")
 return {"status":"PINNED_REGULAR_CA_BUNDLE_VERIFIED","path":CA_BUNDLE,"bytes":CA_BYTES,"sha256":CA_SHA,"symlink":False,"image_id":image}
def stage_probe(archive,destination,stage_helper):
 extractor=load(HERE/"rich_probe_archive.py")
 layout=json.loads((HERE/"rich-probe-archive-layout-v1.json").read_text())
 result=extractor.extract_probe_archive(archive,destination,layout)
 need(sha(destination)==layout["probe"]["sha256"],"RICH_PROBE_ELF_FINAL_SHA")
 return result
def docker_base(stage,source,result_parent,qualification,binding,tls,container_name,supplemental=None):
 return ["sudo","-n","docker","run","--name",container_name,"--init","--network=none","--read-only","--memory=768m","--memory-swap=768m","--cpus=2","--pids-limit=96",
 "--tmpfs","/tmp:rw,nosuid,nodev,size=96m,mode=1777","--cap-drop=ALL","--security-opt=no-new-privileges","--user",str(os.getuid())+":"+str(os.getgid()),"--workdir","/tmp","--add-host","sandbox.localdomain:127.0.0.1",
 "--entrypoint","/var/lang/bin/python3.12","--env","QUALIFICATION_DEFAULT_CA_BUNDLE="+CA_BUNDLE,"--env","PYTHONDONTWRITEBYTECODE=1","--env","PYTHONPATH=/source/python","--env","QUALIFICATION_CONTAINER_IMAGE="+IMAGE,
 "--env","QUALIFICATION_TLS_CERTIFICATE=/tls/cert.pem","--env","QUALIFICATION_TLS_PRIVATE_KEY=/tls/key.pem","--env","QUALIFICATION_TLS_SETUP_RECEIPT=/tls/setup.json",
 "--volume",str(stage)+":/stage:ro","--volume",str(source)+":/source:ro","--volume",str(qualification)+":/qualification:ro","--volume",str(tls)+":/tls:ro",
 "--volume",str(stage/"runtime/bundle/binaries")+":/opt/granular-telemetry:ro",
 "--volume",str(supplemental or qualification/"supplemental")+":/supplemental:ro",
 "--volume",str(result_parent)+":"+str(result_parent)+":rw",IMAGE,"/qualification/pressure_fixture.py",
 "--binary","/stage/runtime/bundle/binaries/telemetry-extension","--launcher-binary","/stage/runtime/bundle/binaries/telemetry-limit-launcher",
 "--probe-binary","/stage/runtime/bundle/binaries/remote-trace-probe","--supplemental-probe-source","/supplemental/src/remote_trace_probe.rs",
 "--source-root","/source","--binding-plan","/qualification/"+binding.name,"--timeout-seconds","120"]
def execute(root,work,output,scenario,review_path,review_sha):
 need(os.environ.get("GITHUB_ACTIONS")=="true" and platform.system()=="Linux" and platform.machine()=="x86_64","HOSTED_LINUX_X86_REQUIRED")
 need(os.environ.get("GITHUB_REF")=="refs/heads/codex/lambda-granular-v3-r10","BRANCH_GUARD")
 root=root.resolve();work=work.resolve();output=output.resolve();rt=Path(os.environ["RUNNER_TEMP"]).resolve()
 need(work.is_relative_to(rt) and output.is_relative_to(rt) and not work.exists() and not output.exists(),"FRESH_RUNNER_TEMP")
 need(sha(review_path)==review_sha,"ROOT_REVIEW_SHA");review=json.loads(review_path.read_text())
 need(review.get("status")=="ROOT_APPROVED_CURRENT_NATIVE_PRESSURE_HOSTED" and review.get("execution_allowed") is True,"ROOT_REVIEW")
 pressure=BASE/"current-native-pressure-qualification-v2"
 global PROBE_SHA
 rich_layout=json.loads((HERE/"rich-probe-archive-layout-v1.json").read_text())
 need(rich_layout.get("status")=="ROOT_REVIEWED_RICH_PRESSURE_PROBE_ARCHIVE" and rich_layout["run_id"]==42102905403,"ACTUAL_RICH_LAYOUT_REQUIRED")
 need(rich_layout["probe"]["sha256"]==PROBE_SHA and rich_layout["probe"]["bytes"]==2664176,"EXACT_ACTUAL_RICH_PROBE_IDENTITY")
 need(isinstance(PROBE_SHA,str) and len(PROBE_SHA)==64 and PROBE_SHA!="c40750c7df38ba754c546adc193fc9765d06abc211ae72ae2a8c45d6f63bb2cc","NO_OLD_PROBE_FALLBACK")
 required=[HERE/"rich_probe_archive.py",HERE/"rich-probe-archive-layout-v1.json",HERE/"run_hosted_pressure.py",HERE/"download_inputs.py",HERE/"download-inputs.json",
   pressure/"pressure_fixture.py",pressure/"run_matrix.py",pressure/"binding-plan-v1.json",
   BASE/"current-bootstrap-hosted-launch-v1/stage_source_bundle.py",
   BASE/"current-bootstrap-qualification-v1/stage_runtime_inputs.py",
   BASE/"current-bootstrap-qualification-v1/candidate-inputs-v1.json",
   BASE/"current-bootstrap-qualification-v1/execute_fixture.py",
   
   BASE.parent/"phase-b-runtime-overlay-v1/overlay-files.original.json",
   root/"evidence/source/freeze.json",root/"evidence/build/manifest.json"]
 rows=review["files"]
 need(len({x["path"] for x in rows})==len(rows) and {str(p.relative_to(root)) for p in required}.issubset({x["path"] for x in rows}),"REVIEWED_DEPENDENCY_CLOSURE")
 for row in rows:
  rel=Path(row["path"]);need(not rel.is_absolute() and ".." not in rel.parts,"REVIEWED_SOURCE_PATH")
  p=root
  for part in rel.parts:
   p=p/part;need(not p.is_symlink(),"REVIEWED_SOURCE_SYMLINK")
  need(p.is_file() and p.stat().st_size==row["bytes"] and sha(p)==row["sha256"],"REVIEWED_FILE_DRIFT")
 pressure=BASE/"current-native-pressure-qualification-v2";matrix=load(pressure/"run_matrix.py")
 need(scenario in {s["id"] for s in matrix.scenarios()},"SCENARIO")
 work.mkdir();output.mkdir();stage=work/"stage"
 downloader=load(HERE/"download_inputs.py");downloader.download(stage,HERE/"download-inputs.json")
 bootstrap=BASE/"current-bootstrap-hosted-launch-v1";stager=load(bootstrap/"stage_source_bundle.py");stager.build(root,stage/"source-bundle")
 source=stage/"source-bundle/source";freeze=json.loads((root/"evidence/source/freeze.json").read_text());frozen={x["path"]:x for x in freeze["artifacts"]}
 binding_path=pressure/"binding-plan-v1.json";binding=json.loads(binding_path.read_text())
 for row in binding["current_probe_sources"]:
  rel=row["path"];p=root/rel;need(not p.is_symlink() and p.is_file() and sha(p)==row["sha256"] and p.stat().st_size==row["bytes"],"FROZEN_PRESSURE_SOURCE")
  need(frozen.get(rel,{}).get("sha256")==row["sha256"],"FREEZE_PRESSURE_SOURCE_BINDING")
  dest=source/rel;dest.parent.mkdir(parents=True,exist_ok=True)
  if dest.exists():need(sha(dest)==row["sha256"],"SOURCE_COPY_ALREADY_DIFFERS")
  else:shutil.copyfile(p,dest)
 supplemental=stage/"supplemental";supplemental.mkdir()
 supplemental_files=binding["supplemental_probe_files"]
 need({x["staged_path"] for x in supplemental_files}=={"Cargo.toml","Cargo.lock","src/remote_trace_probe.rs"} and len(supplemental_files)==3,"SUPPLEMENTAL_SOURCE_SET")
 for row in supplemental_files:
  rel=Path(row["path"]);destrel=Path(row["staged_path"])
  need(not rel.is_absolute() and ".." not in rel.parts and not destrel.is_absolute() and ".." not in destrel.parts,"SUPPLEMENTAL_PATH")
  p=root/rel
  need(not p.is_symlink() and p.is_file() and p.stat().st_size==row["bytes"] and sha(p)==row["sha256"],"SUPPLEMENTAL_SOURCE_IDENTITY")
  dest=supplemental/destrel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest)
 helpers=load(BASE/"current-bootstrap-qualification-v1/stage_runtime_inputs.py");runtime=stage/"runtime";runtime.mkdir()
 doc=json.loads((BASE/"current-bootstrap-qualification-v1/candidate-inputs-v1.json").read_text())
 helpers._stage_packages(stage,runtime,doc);helpers._stage_native_result(stage,runtime,doc)
 stage_probe(stage/"incoming/probe.zip",runtime/"bundle/binaries/remote-trace-probe",helpers)
 helpers.extract_overlay_tar(stage/"incoming/overlay.tar.gz",runtime/"overlay",root/helpers.OVERLAY_MANIFEST_REL)
 run_command(["sudo","-n","docker","load","--input",str(stage/"incoming/image.tar")],120)
 image=json.loads(run_command(["sudo","-n","docker","image","inspect",IMAGE],30).stdout)[0]
 need(image["Id"]==IMAGE and image["Architecture"]=="amd64","DOCKER_IMAGE_IDENTITY")
 (output/"ca-bundle-preflight.json").write_text(json.dumps(verify_ca_bundle(IMAGE),indent=2)+"\n")
 observed_binaries={role:sha(runtime/"bundle/binaries"/name) for role,name in (("worker","bootstrap"),("helper","telemetry-extension"),("launcher","telemetry-limit-launcher"),("probe","remote-trace-probe"))}
 need(observed_binaries=={"worker":"52069d3bb97e1eaca3722fbbcf03eac34f348957a03b76ac2199fa6c20807ccf","helper":"180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430","launcher":"171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b","probe":PROBE_SHA},"STAGED_BINARY_IDENTITIES")
 observed_worker_package=sha(runtime/"packages/worker.zip")
 need(observed_worker_package==doc["packages"]["worker.zip"]["sha256"],"WORKER_PACKAGE_IDENTITY")
 shutil.copytree(stage/"source-bundle",output/"source-bundle")
 shutil.copytree(supplemental,output/"supplemental-source")
 shutil.copyfile(stage/"download-proof.json",output/"download-proof.json")
 shutil.copyfile(HERE/"download-inputs.json",output/"download-inputs.json")
 snapshots=output/"execution-sources";snapshots.mkdir()
 for row in review["files"]:
  src=root/row["path"]
  if src.suffix not in (".py",".json"):continue
  dest=snapshots/row["path"];dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,dest)
 shutil.copyfile(review_path,output/"root-execution-review.json")
 closure=[]
 for child in sorted((output/"source-bundle").rglob("*")):
  if child.is_symlink():raise ValueError("SOURCE_RESULT_SYMLINK")
  if child.is_file():closure.append({"path":child.relative_to(output).as_posix(),"bytes":child.stat().st_size,"sha256":sha(child)})
 (output/"staged-source-closure.json").write_text(json.dumps({"files":closure,"source_freeze_sha256":stager.FREEZE_SHA,"build_manifest_sha256":stager.BUILD_SHA},indent=2)+"\n")
 scanner=load(BASE/"current-bootstrap-qualification-v1/execute_fixture.py")
 tls=work/"tls";tls.mkdir(mode=0o700)
 run_command(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=127.0.0.1","-addext","subjectAltName=IP:127.0.0.1,DNS:localhost","-addext","basicConstraints=critical,CA:FALSE","-addext","extendedKeyUsage=serverAuth","-keyout",str(tls/"key.pem"),"-out",str(tls/"cert.pem")],20)
 (tls/"key.pem").chmod(0o600)
 (tls/"setup.json").write_text(json.dumps({"status":"OUTER_GUEST_OPENSSL_TLS_ASSETS_READY","public_certificate_sha256":sha(tls/"cert.pem"),"test_private_key_sha256":sha(tls/"key.pem"),"private_key_archived":False})+"\n")
 # Overlay Python files are bind-mounted at their exact image runtime locations.
 overlay=runtime/"overlay"
 captured={};watch_errors=[];stop=threading.Event()
 container_name="current-pressure-"+os.environ["GITHUB_RUN_ID"]+"-"+scenario.replace("_","-")
 base=docker_base(stage,source,output,pressure,binding_path,tls,container_name,supplemental)
 for name in ("bin","lib"):
  index=base.index(IMAGE)
  base[index:index]=["--volume",str(overlay/name)+":/var/lang/"+name+":ro"]
 def watch():
  deadline=time.monotonic()+matrix.scenario_timeout(next(x for x in matrix.scenarios() if x["id"]==scenario))+10
  while not stop.is_set() and time.monotonic()<deadline:
   try:
    info=json.loads(run_command(["sudo","-n","docker","inspect",container_name],5).stdout)[0]
    pid=info["State"]["Pid"]
    if pid>0 and not captured:
     hoststat=matrix._read_proc_stat(Path("/proc")/str(pid)/"stat",pid)
     raw=run_command(["sudo","-n","docker","exec",container_name,"/bin/cat","/proc/1/stat"],5).stdout.decode()
     inside=matrix._parse_proc_stat(raw,1)
     identity_status=run_command(["sudo","-n","docker","exec",container_name,"/bin/cat","/proc/1/status"],5).stdout.decode()
     ids={line.split(":",1)[0]:[int(x) for x in line.split(":",1)[1].split()] for line in identity_status.splitlines() if line.startswith(("Uid:","Gid:"))}
     need(ids.get("Uid")==[os.getuid()]*4 and ids.get("Gid")==[os.getgid()]*4,"CONTAINER_HOST_UID_GID_BINDING")
     cgraw=run_command(["sudo","-n","docker","exec",container_name,"/bin/cat","/sys/fs/cgroup/memory.max","/sys/fs/cgroup/memory.swap.max","/sys/fs/cgroup/pids.max","/sys/fs/cgroup/cpu.max"],5).stdout.decode().splitlines()
     need(len(cgraw)==4,"CGROUP_V2_OBSERVATION")
     cgroup=dict(zip(("memory.max","memory.swap.max","pids.max","cpu.max"),cgraw))
     cpu=cgroup["cpu.max"].split()
     need(cgroup["memory.max"]=="805306368" and cgroup["memory.swap.max"]=="0" and cgroup["pids.max"]=="96" and len(cpu)==2 and cpu[0]!="max" and int(cpu[0])==2*int(cpu[1]),"CGROUP_HOSTING_ALLOWANCE")
     captured.update({"host_pid":pid,"host_start_ticks":hoststat["starttime"],"container_pid":1,
       "container_start_ticks":inside["starttime"],"container_id":info["Id"],"image_id":info["Image"],"configured_user":info["Config"].get("User"),"observed_uid":ids["Uid"],"observed_gid":ids["Gid"],"hosting_allowance":{"memory":info["HostConfig"]["Memory"],"memory_swap":info["HostConfig"]["MemorySwap"],"nano_cpus":info["HostConfig"]["NanoCpus"],"pids_limit":info["HostConfig"]["PidsLimit"],"tmpfs":info["HostConfig"].get("Tmpfs")},"observed_cgroup_v2":cgroup})
    total=sum(p.stat().st_size for p in output.rglob("*") if p.is_file())
    if total>512*1024**2:
     watch_errors.append("RAW_RESULT_512_MIB_THRESHOLD")
     run_command(["sudo","-n","docker","rm","-f",container_name],10);return
   except (subprocess.CalledProcessError,subprocess.TimeoutExpired,FileNotFoundError,ProcessLookupError):
    pass
   except Exception as error:
    watch_errors.append(type(error).__name__);return
   stop.wait(.1)
 watcher=threading.Thread(target=watch,daemon=True);watcher.start()
 result=None
 try:
  result=matrix.execute(base_command=base,output_root=output/"matrix",scenario_id=scenario)
  (output/"execution.json").write_text(json.dumps(result,indent=2)+"\n")
 finally:
  stop.set();watcher.join(7)
  cleanup=subprocess.run(["sudo","-n","docker","rm","-f",container_name],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
  absent=subprocess.run(["sudo","-n","docker","inspect",container_name],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5).returncode!=0
  hoststat=matrix._read_proc_stat(Path("/proc")/str(os.getpid())/"stat",os.getpid())
  binding_receipt={"schema":"current-native-pressure-host-binding-v1","status":"HOST_JOB_IDENTITIES_RECORDED_NOT_ADMISSION",
    "scenario_id":scenario,"github":{"run_id":int(os.environ["GITHUB_RUN_ID"]),"run_attempt":int(os.environ["GITHUB_RUN_ATTEMPT"]),
      "job_id":os.environ["GITHUB_JOB"]+":"+scenario,"job_name":os.environ["GITHUB_JOB"],"matrix_scenario":scenario,
      "workflow_ref":os.environ["GITHUB_WORKFLOW_REF"],"sha":os.environ["GITHUB_SHA"]},
    "host":{"os":platform.system(),"arch":platform.machine(),"boot_id":Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
      "controller_pid":os.getpid(),"controller_start_ticks":hoststat["starttime"],"uid":os.getuid(),"gid":os.getgid()},"container":captured,
    "inputs":{"source_freeze_sha256":stager.FREEZE_SHA,"build_manifest_sha256":stager.BUILD_SHA,
      "worker_sha256":observed_binaries["worker"],"worker_package_sha256":observed_worker_package,"helper_sha256":observed_binaries["helper"],
      "launcher_sha256":observed_binaries["launcher"],"probe_sha256":observed_binaries["probe"]},
    "cleanup":{"container_absent":absent,"watch_errors":watch_errors,"tls_private_key_uploaded":False},
    "campaign_admission":False}
  (output/"host-binding.json").write_text(json.dumps(binding_receipt,indent=2)+"\n")
  key_material=(tls/"key.pem").read_bytes() if (tls/"key.pem").exists() else None
  if (tls/"key.pem").exists():(tls/"key.pem").unlink()
  private_scan=scanner.scan_private_material(output,work/"quarantined-private-material",key_material)
  (output/"private-material-scan.json").write_text(json.dumps(private_scan,indent=2)+"\n")
  need(not (tls/"key.pem").exists() and not private_scan["found"],"PRIVATE_MATERIAL_FINALIZATION_REFUSED")
 need(captured and not watch_errors and absent,"HOST_BINDING_OR_CLEANUP_INCOMPLETE")
 need(result and result["status"]=="SCENARIO_COMPLETE","PRESSURE_SCENARIO_INCOMPLETE")

def main():
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,default=Path.cwd());p.add_argument("--work",type=Path,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--scenario",required=True);p.add_argument("--review",type=Path,required=True);p.add_argument("--review-sha256",required=True);a=p.parse_args();execute(a.root,a.work,a.output,a.scenario,a.review,a.review_sha256)
if __name__=="__main__":main()
