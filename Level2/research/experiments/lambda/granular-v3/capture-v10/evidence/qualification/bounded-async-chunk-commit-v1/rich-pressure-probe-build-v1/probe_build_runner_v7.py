import argparse,hashlib,importlib.util,json,os,platform,shutil,signal,stat,subprocess,threading,time
from pathlib import Path
HERE=Path(__file__).resolve().parent; ROOT=HERE.parents[3]; BASE=ROOT/"evidence/qualification/bounded-async-chunk-commit-v1"; W=BASE/"hosted-native-build-v1/workflow-v1"; S=W/"source-closure-v2"
DRIVER_SHA="6837feef55a18ebca2642bcf312a25c0f9f3690de0d4c68b4ddfb8f3dcacc016"; VERIFY_SHA="cdc984d8a0e94685019b20660b91d7718fbf767ab9259058d403ada5884689c5"; HTTP_SHA="1542ac4db82895afe88502bb5cc10479b545c68f610135c2d4b4d79ee49b6808"; HEADROOM_SHA="7998d20c3af2f5a7341b8783bad8be434f4560b35e482ec1fe4e909a29f810df"; HEADROOM_REVIEW=BASE/"synthetic-probe-build-runner-v6/root-headroom-review-v1.json"; HEADROOM_REVIEW_SHA="5f2687aeb3bbd8ea2980aea5d4997e66fea51b8672fded4456b8ed546e3940eb"; SOURCE="54d22f729c00594b08b956d4d877e61ef49f65678bf9c38cccebf9d9a11f458a"; SRC_REVIEW="747a2313fef37194ffd5f209ef950ff70390752eb861089898bcb038695e18c5"; SRC_AUDIT="2c09bc47097db9cbffeb50840465df84a01e4c80b8cb948600360b14970c0a6c"; ARCHIVE="d3434bbb9e8254e725235d39fc2652cf6dfd68771e4d577a666564d58757b026"; ARCHIVE_BYTES=70805521
TM="a21082bb0152134af4898044016841e4696e7018ae6795b3d64a5f5fbcd58eb9"; TR="b4a688b9e61f43a1b6792876df6ea5937c205138224e2036fd6943fc02c1d7fa"; PROVISIONED="1fe9770fccfb430a1f04f2e7a36099648fdf3fd9869a64dcccb314d497e3fd5e"
PR=BASE/"rich-pressure-probe-build-v1/independent-derivation-review-v1.json"; PR_SHA="e408186ab2f51181a8a6054008aa7c2a832815cf2bc3316e7a03980bdad3c78a"
PROBE=BASE/"rich-pressure-probe-build-v1/remote_trace_probe.rs"; PROBE_SHA="4d68d99634ed75ec9be889a3d6f23ca084349ccfc9c0c05e6210e8bfc9f6edc7"; PROBE_BYTES=7008; BASE_PROBE="c218bc498bfcbca2a930d9a4cf197fb8520da886654ed7f0d3d3e3d5ba687e9f"
DEPS={"src/bin/worker_remote_trace.rs":("e44fda6d8e5a32191162378e4deba6146016daa3bb0827274459262f353b6ebf",41773),"src/worker_chunk_ipc.rs":("41dd8d3d4f62228e342f9a6874d7d549a14b221e25fcc9fe0518bc7ca7af3697",61388)}
TIMEOUT=5100; START=10*1024**3; STOP=2*1024**3; LOGCAP=16*1024**2
SOURCE_RECEIPT_LIMIT=16*1024**2
SOURCE_MEMBERS=24408
SOURCE_BYTES=438547105
class Refusal(RuntimeError):pass
def sha(b):return hashlib.sha256(b).hexdigest()
def hf(p,cap=2*1024**3):
 p=Path(p);s=p.lstat()
 if not stat.S_ISREG(s.st_mode) or stat.S_ISLNK(s.st_mode) or s.st_size>cap:raise Refusal("FILE_TYPE_SIZE")
 h=hashlib.sha256();n=0
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""):h.update(b);n+=len(b)
 if n!=s.st_size:raise Refusal("FILE_SHORT")
 return h.hexdigest(),n
def rj(p,want,cap=4*1024**2):
 p=Path(p);s=p.lstat()
 if not stat.S_ISREG(s.st_mode) or stat.S_ISLNK(s.st_mode) or s.st_size>cap:raise Refusal("JSON_TYPE_SIZE")
 fd=os.open(p,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)); chunks=[];n=0
 try:
  while True:
   b=os.read(fd,min(1048576,cap-n+1))
   if not b:break
   n+=len(b)
   if n>cap:raise Refusal("JSON_LIMIT")
   chunks.append(b)
 finally:os.close(fd)
 raw=b"".join(chunks)
 if sha(raw)!=want:raise Refusal("JSON_SHA")
 x=json.loads(raw)
 if not isinstance(x,dict):raise Refusal("JSON_OBJECT")
 return x
def mod(p,n):
 s=importlib.util.spec_from_file_location(n,p);x=importlib.util.module_from_spec(s);s.loader.exec_module(x);return x
def verify_headroom_review(path=None,expected_sha=HEADROOM_REVIEW_SHA):
 path=Path(path) if path is not None else HEADROOM_REVIEW
 hr=rj(path,expected_sha)
 expected={
  "schema":"probe-ephemeral-headroom-root-review-v1",
  "status":"ROOT_APPROVED_PROBE_EPHEMERAL_HEADROOM_PREPARATION",
  "helper_path":"evidence/qualification/bounded-async-chunk-commit-v1/hosted-native-build-v1/workflow-v1/native-sparse-checkout-v1/prepare_hosted_headroom.py",
  "helper_sha256":HEADROOM_SHA,
  "cleanup_paths":["/usr/local/lib/android","/usr/share/dotnet"],
  "cleanup_timeout_seconds":120,
  "minimum_start_free_bytes":START,
  "stop_free_bytes":STOP,
  "campaign_admission":False,
  "lambda_invoked":False,
 }
 for key,value in expected.items():
  if hr.get(key)!=value:raise Refusal("HEADROOM_REVIEW_FIELD:"+key)
 if hf(W/"native-sparse-checkout-v1/prepare_hosted_headroom.py")[0]!=HEADROOM_SHA:raise Refusal("HEADROOM_HELPER_PIN")
 return hr

def authority():
 c=json.loads((HERE/"candidate-v1.json").read_bytes())
 if c.get("schema")!="rich-pressure-probe-hosted-build-candidate-v1" or c.get("status")!="DRAFT_ROOT_REVIEW_REQUIRED" or any(c.get(k)is not False for k in ("execution_allowed","build_executed","lambda_invoked","campaign_admission")):raise Refusal("CANDIDATE_STATE")
 if c.get("runner",{}).get("sha256")!=hf(HERE/"probe_build_runner_v7.py")[0]:raise Refusal("RUNNER_PIN")
 mref=c.get("source_manifest",{}); m=rj(HERE/"source-manifest-v1.json",mref.get("sha256",""))
 if mref.get("path")!="evidence/qualification/bounded-async-chunk-commit-v1/rich-pressure-probe-build-v1/source-manifest-v1.json":raise Refusal("MANIFEST_PATH")
 rows=m.get("files",[]); expected={"README.md","probe_build_runner_v7.py","test_probe_build_runner_v7.py","hosted-probe-build-candidate-v1.yml"}
 if len(rows)!=4 or {r.get("path") for r in rows}!=expected:raise Refusal("MANIFEST_SET")
 for r in rows:
  if hf(HERE/r["path"])!=(r["sha256"],r["bytes"]):raise Refusal("MANIFEST_FILE")
 if hf(W/"build_native_driver_v3.py")[0]!=DRIVER_SHA or hf(W/"verify_bundle_v2.py")[0]!=VERIFY_SHA or hf(W/"http_get_receipt.py")[0]!=HTTP_SHA:raise Refusal("PIPELINE_SOURCE_PIN")
 verify_headroom_review()
 inputs=rj(W/"workflow-inputs-v2.json","2db8606ff32e520f7dae1df7fb48f0013dbec564ada8633b2d25208346578cd3")
 review=rj(S/"root-source-input-review-v2.json",SRC_REVIEW); audit=rj(S/"source-audit-v2.json",SRC_AUDIT); pr=rj(PR,PR_SHA)
 src=inputs["source"]; tool=inputs["toolchain"]
 if src["candidate_manifest_sha256"]!=SOURCE or review.get("status")!="ROOT_APPROVED_HOSTED_NATIVE_BUILD_INPUTS" or review.get("campaign_admission") is not False or review.get("lambda_dispatch_authorized") is not False:raise Refusal("SOURCE_APPROVAL")
 if src["root_input_review_sha256"]!=SRC_REVIEW or src["independent_remote_audit_sha256"]!=SRC_AUDIT or (src["source_archive"]["sha256"],src["source_archive"]["bytes"])!=(ARCHIVE,ARCHIVE_BYTES):raise Refusal("SOURCE_ARCHIVE_PIN")
 if audit.get("status")!="FULL_REMOTE_ARCHIVE_AND_ALL_SOURCE_MEMBER_BYTES_VERIFIED" or audit.get("campaign_admission") is not False:raise Refusal("SOURCE_AUDIT")
 if tool.get("toolchain_manifest_sha256")!=TM or tool.get("toolchain_root_review_sha256")!=TR:raise Refusal("TOOLCHAIN_REVIEW")
 if pr.get("status")!="PATH_ONLY_DERIVATION_AND_CURRENT_DEPENDENCIES_VERIFIED_NOT_COMPILED" or pr.get("derived_sha256")!=PROBE_SHA or pr.get("lambda_invoked") is not False or c.get("probe_derivation",{}).get("root_review_sha256")!=PR_SHA:raise Refusal("PROBE_REVIEW")
 validate_rich_probe_contract(PROBE)
 return c,inputs
def validate_rich_probe_contract(path):
 raw=Path(path).read_bytes()
 required=(b"const MAX_ROUNDS: u32 = 20;",b"const HEAP_CAP: usize = 16 * 1024 * 1024;",b"const EVENT_COUNT: u64 = 50_000;",b"--fail-closed-exhaustion",b"SUPPLEMENTAL_FALLIBLE_EXHAUSTION observed=true",b"IN_SCOPE_NULL_NO_SYSTEM_FALLBACK_SOURCE_BOUND")
 if not all(x in raw for x in required):raise Refusal("RICH_PROBE_STATIC_PROTOCOL")
 return {"maximum_rounds":20,"event_count":50000,"static_contracts_checked":len(required)}
def read_source_receipt(verifier,path,expected_sha,inputs):
 try:
  receipt,raw=verifier.read_bounded_json(path,expected_sha,limit=SOURCE_RECEIPT_LIMIT)
 except Exception as e:
  raise Refusal("SOURCE_RECEIPT_READ:"+type(e).__name__+":"+str(e)[:120]) from None
 src=inputs.get("source",{})
 extracted=receipt.get("source_extraction",{})
 if receipt.get("schema")!="hosted-native-build-input-verification-v1":raise Refusal("SOURCE_RECEIPT_SCHEMA")
 if receipt.get("status")!="SOURCE_ARCHIVE_SAFE_EXTRACTED_NOT_BUILD_ADMITTED":raise Refusal("SOURCE_RECEIPT_STATUS")
 if receipt.get("source_manifest_sha256")!=SOURCE:raise Refusal("SOURCE_RECEIPT_MANIFEST")
 if receipt.get("source_input_review_sha256")!=src.get("root_input_review_sha256"):raise Refusal("SOURCE_RECEIPT_REVIEW")
 if receipt.get("independent_remote_audit_sha256")!=src.get("independent_remote_audit_sha256"):raise Refusal("SOURCE_RECEIPT_AUDIT")
 if receipt.get("source_archive")!=src.get("source_archive"):raise Refusal("SOURCE_RECEIPT_ARCHIVE")
 if extracted.get("member_count")!=SOURCE_MEMBERS or extracted.get("raw_bytes")!=SOURCE_BYTES:raise Refusal("SOURCE_RECEIPT_EXTRACTION_COUNTS")
 if receipt.get("lambda_invoked") is not False or receipt.get("campaign_admission") is not False:raise Refusal("SOURCE_RECEIPT_SCOPE")
 return receipt

def validate_preflight_receipt_options(verifier,path,expected_sha,inputs):
 if (path is None)!=(expected_sha is None):raise Refusal("SOURCE_RECEIPT_OPTION_PAIR")
 if path is None:return None
 return read_source_receipt(verifier,path,expected_sha,inputs)

def overlay(root):
 root=Path(root).resolve(strict=True)
 if hf(root/"src/bin/remote_trace_probe.rs")!=(BASE_PROBE,7259):raise Refusal("BASE_PROBE")
 for rel,(want,n) in DEPS.items():
  if hf(root/rel)!=(want,n):raise Refusal("DEPENDENCY")
 if hf(PROBE,16*1024**2)!=(PROBE_SHA,PROBE_BYTES):raise Refusal("OVERLAY_SOURCE")
 dst=root/"src/bin/remote_trace_probe.rs";tmp=dst.with_name(".probe-v6.tmp")
 if dst.is_symlink() or tmp.exists() or tmp.is_symlink():raise Refusal("OVERLAY_DEST")
 with PROBE.open("rb") as i,tmp.open("xb") as o:shutil.copyfileobj(i,o,1048576);o.flush();os.fsync(o.fileno())
 os.chmod(tmp,stat.S_IMODE(dst.stat().st_mode));os.replace(tmp,dst)
 if hf(dst)!=(PROBE_SHA,PROBE_BYTES):raise Refusal("OVERLAY_READBACK")
 return {"path":"src/bin/remote_trace_probe.rs","sha256":PROBE_SHA,"bytes":PROBE_BYTES,"production_tree_modified":False}
def command(cargo):return[cargo,"build","--offline","--locked","--target","x86_64-unknown-linux-gnu","--bin","remote-trace-probe","-j2"]
def review_exec(p,want,csha):
 x=rj(p,want,262144)
 if x.get("schema")!="rich-pressure-probe-hosted-build-execution-review-v1" or x.get("status")!="ROOT_APPROVED_SYNTHETIC_PROBE_HOSTED_BUILD" or x.get("candidate_sha256")!=csha or x.get("source_candidate_sha256")!=SOURCE or x.get("source_review_sha256")!=SRC_REVIEW or x.get("toolchain_manifest_sha256")!=TM or x.get("probe_derivation_review_sha256")!=PR_SHA or x.get("build_timeout_seconds")!=TIMEOUT or x.get("disk_stop_free_bytes")!=STOP or x.get("max_jobs")!=2 or x.get("campaign_admission") is not False or x.get("lambda_invoked") is not False or x.get("workflow_sha256")!=hf(HERE/"hosted-probe-build-candidate-v1.yml")[0] or x.get("headroom_helper_sha256")!=HEADROOM_SHA or x.get("headroom_root_review_sha256")!=HEADROOM_REVIEW_SHA or x.get("allow_hosted_sdk_cleanup") is not True or x.get("headroom_cleanup_paths")!=["/usr/local/lib/android","/usr/share/dotnet"]:raise Refusal("EXECUTION_REVIEW")
def drain(pipe,path,stats,key,cap=LOGCAP):
 h=hashlib.sha256();seen=saved=0
 with Path(path).open("xb") as out:
  while True:
   b=pipe.read(65536)
   if not b:break
   h.update(b);seen+=len(b)
   if saved<cap:
    q=b[:cap-saved];out.write(q);saved+=len(q)
  out.flush();os.fsync(out.fileno())
 stats[key]={"seen":seen,"saved":saved,"truncated":seen>saved,"sha256":h.hexdigest()}
def durable_json(path,obj):
 path=Path(path); raw=(json.dumps(obj,sort_keys=True,indent=2)+"\n").encode()
 fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o600)
 try:
  view=memoryview(raw)
  while view:
   n=os.write(fd,view)
   if n<=0:raise Refusal("DURABLE_RECORD_WRITE")
   view=view[n:]
  os.fsync(fd)
 finally:os.close(fd)
 fd=os.open(path.parent,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
def build_env(driver,tool,out):
 env=driver.sanitized_build_env(os.environ,tool["tools"],out)
 env["CARGO_NET_OFFLINE"]="true";env["CARGO_INCREMENTAL"]="0";env["CARGO_PROFILE_DEV_DEBUG"]="0"
 return env
def source_after_build(driver,info,expected_member_count=24408):
 root=Path(info["root"]); rows=info.get("member_rows")
 if not isinstance(rows,list) or len(rows)!=expected_member_count:raise Refusal("POST_BUILD_SOURCE_ROW_COUNT")
 names=[r.get("path") for r in rows]
 if names!=sorted(set(names)):raise Refusal("POST_BUILD_SOURCE_ROWS_INVALID")
 paths=driver.source_pathset(root)
 if paths!=set(names):raise Refusal("POST_BUILD_SOURCE_PATHSET")
 checked=0
 for row in rows:
  rel=row["path"]
  expected=(PROBE_SHA,PROBE_BYTES,row["mode"]) if rel=="src/bin/remote_trace_probe.rs" else (row["sha256"],row["bytes"],row["mode"])
  f=driver.safe_relative(root,rel);got,n,st=driver.hash_file(f,driver.MAX_SOURCE_BYTES)
  if (got,n,stat.S_IMODE(st.st_mode))!=expected:raise Refusal("POST_BUILD_SOURCE_CHANGED:"+rel)
  checked+=1
 st=root.stat();before=info["root_identity"]
 if (st.st_dev,st.st_ino,stat.S_IMODE(st.st_mode))!=(before["dev"],before["inode"],before["mode"]):raise Refusal("POST_BUILD_ROOT_IDENTITY")
 return {"derived_source_unchanged_after_build":True,"member_count":checked,"only_expected_overlay":"src/bin/remote_trace_probe.rs"}
def copy_probe(source,out):
 dest=Path(out)/"bin/remote-trace-probe";dest.parent.mkdir(mode=0o755,exist_ok=True)
 if dest.exists() or dest.is_symlink():raise Refusal("PROBE_ARTIFACT_EXISTS")
 with Path(source).open("rb") as inp:
  fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o755)
  try:
   while True:
    b=inp.read(1048576)
    if not b:break
    view=memoryview(b)
    while view:
     n=os.write(fd,view)
     if n<=0:raise Refusal("PROBE_COPY_WRITE")
     view=view[n:]
   os.fsync(fd)
  finally:os.close(fd)
 os.chmod(dest,0o755)
 if hf(dest,512*1024**2)!=hf(source,512*1024**2):raise Refusal("PROBE_COPY_READBACK")
 return dest

def smoke_probe(artifact,out,timeout=10,cap=65536):
 out=Path(out); stdout=out/"probe-smoke.stdout.log"; stderr=out/"probe-smoke.stderr.log"
 durable_json(out/"probe-smoke-start-intent.json",{"status":"PROBE_SMOKE_START_INTENT","argv":[str(artifact),"--fail-closed-exhaustion"],"timeout_seconds":timeout,"log_cap_bytes":cap})
 p=subprocess.Popen([str(artifact),"--fail-closed-exhaustion"],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
 durable_json(out/"probe-smoke-started.json",{"status":"PROBE_SMOKE_STARTED","pid":p.pid,"argv":[str(artifact),"--fail-closed-exhaustion"]})
 stats={}; ts=[threading.Thread(target=drain,args=(p.stdout,stdout,stats,"stdout",cap),daemon=True),threading.Thread(target=drain,args=(p.stderr,stderr,stats,"stderr",cap),daemon=True)]
 for t in ts:t.start()
 timed_out=False
 try:p.wait(timeout=timeout)
 except subprocess.TimeoutExpired:
  timed_out=True
  try:os.killpg(p.pid,signal.SIGTERM)
  except ProcessLookupError:pass
  try:p.wait(timeout=2)
  except subprocess.TimeoutExpired:
   try:os.killpg(p.pid,signal.SIGKILL)
   except ProcessLookupError:pass
   p.wait(timeout=2)
 for t in ts:t.join(3)
 if any(t.is_alive() for t in ts):raise Refusal("PROBE_SMOKE_LOG_DRAIN")
 p.stdout.close();p.stderr.close()
 stdout_text=stdout.read_text(errors="replace") if stdout.exists() else ""
 success=(not timed_out and p.returncode==0 and not any(v["truncated"] for v in stats.values()) and "observed=true" in stdout_text and "IN_SCOPE_NULL_NO_SYSTEM_FALLBACK_SOURCE_BOUND" in stdout_text)
 receipt={"schema":"rich-pressure-probe-build-smoke-v1","status":"PROBE_SMOKE_PASSED" if success else "PROBE_SMOKE_FAILED","argv":[str(artifact),"--fail-closed-exhaustion"],"timeout_seconds":timeout,"timed_out":timed_out,"exit_code":p.returncode,"logs":stats,"observed_marker":"observed=true" in stdout_text,"fallback_marker":"IN_SCOPE_NULL_NO_SYSTEM_FALLBACK_SOURCE_BOUND" in stdout_text,"campaign_admission":False,"lambda_invoked":False}
 durable_json(out/"probe-smoke-receipt.json",receipt)
 if not success:raise Refusal("PROBE_SMOKE_FAILED")
 return receipt

def run(cwd,out,tool,driver,source_info):
 if platform.system()!="Linux" or platform.machine().lower() not in ("x86_64","amd64"):raise Refusal("X86_HOST")
 out=Path(out)
 if out.exists() or out.is_symlink():raise Refusal("OUTPUT_EXISTS")
 out.mkdir(parents=True)
 if shutil.disk_usage(out.parent).free<START:raise Refusal("DISK_START")
 tools=tool["tools"];cmd=command(tools["cargo"]["path"]);env=build_env(driver,tool,out)
 machine={"system":platform.system(),"machine":platform.machine(),"release":platform.release(),"node":platform.node()}
 durable_json(out/"build-start-intent.json",{"status":"BUILD_START_INTENT_RECORDED","utc_ns":time.time_ns(),"argv":cmd,"cwd":str(cwd),"machine":machine,"timeout_seconds":TIMEOUT,"disk_start_free_bytes":START,"disk_stop_free_bytes":STOP})
 p=subprocess.Popen(cmd,cwd=cwd,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
 durable_json(out/"build-started.json",{"status":"BUILD_PROCESS_STARTED","utc_ns":time.time_ns(),"pid":p.pid,"argv":cmd,"machine":machine})
 stats={};ts=[threading.Thread(target=drain,args=(p.stdout,out/"build.stdout.log",stats,"stdout"),daemon=True),threading.Thread(target=drain,args=(p.stderr,out/"build.stderr.log",stats,"stderr"),daemon=True)]
 for t in ts:t.start()
 end=time.monotonic()+TIMEOUT;reason=None
 while p.poll() is None:
  if time.monotonic()>=end:reason="BUILD_TIMEOUT";break
  if shutil.disk_usage(out.parent).free<STOP:reason="DISK_STOP";break
  time.sleep(1)
 if reason:
  try:os.killpg(p.pid,signal.SIGTERM)
  except ProcessLookupError:pass
  try:p.wait(timeout=5)
  except subprocess.TimeoutExpired:
   try:os.killpg(p.pid,signal.SIGKILL)
   except ProcessLookupError:pass
   p.wait(timeout=5)
 else:p.wait()
 for t in ts:t.join(10)
 if any(t.is_alive() for t in ts):raise Refusal("LOG_DRAIN")
 if reason:raise Refusal(reason)
 if p.returncode!=0 or any(x["truncated"] for x in stats.values()):raise Refusal("BUILD_FAILED_OR_LOG_TRUNCATED")
 source_after=source_after_build(driver,source_info)
 elf=out/"target/x86_64-unknown-linux-gnu/debug/remote-trace-probe"
 with elf.open("rb") as f:data=f.read(64)
 if data[:4]!=b"\x7fELF" or data[4]!=2 or data[5]!=1 or int.from_bytes(data[18:20],"little")!=62 or not elf.stat().st_mode&0o111:raise Refusal("ELF_INVALID")
 artifact=copy_probe(elf,out)
 smoke=smoke_probe(artifact,out)
 h,n=hf(artifact,512*1024**2)
 return {"status":"RICH_PRESSURE_PROBE_BUILT_NOT_QUALIFIED","build_executed":True,"argv":cmd,"elf":{"sha256":h,"bytes":n,"path":str(artifact),"mode":stat.S_IMODE(artifact.stat().st_mode)},"smoke":smoke,"source_after_build":source_after,"logs":stats,"machine":machine,"campaign_admission":False,"lambda_invoked":False}
def main():
 a=argparse.ArgumentParser();a.add_argument("--preflight-only",action="store_true");a.add_argument("--source-root",type=Path);a.add_argument("--source-archive",type=Path);a.add_argument("--source-response",type=Path);a.add_argument("--source-verification",type=Path);a.add_argument("--source-verification-sha256");a.add_argument("--toolchain-root",type=Path);a.add_argument("--output",type=Path);a.add_argument("--execution-review",type=Path);a.add_argument("--execution-review-sha256");x=a.parse_args()
 out=Path(x.output) if x.output else None
 try:
  c,inputs=authority()
  if x.preflight_only:
   verifier=mod(W/"verify_bundle_v2.py","bundle_v6_preflight")
   preflight_source_receipt=validate_preflight_receipt_options(verifier,x.source_verification,x.source_verification_sha256,inputs)
   review_bound=False
   if x.execution_review and x.execution_review_sha256:
    review_exec(x.execution_review,x.execution_review_sha256,sha((HERE/"candidate-v1.json").read_bytes()));review_bound=True
   tool_identity=None
   if x.toolchain_root:
    prov=Path(x.toolchain_root)/"toolchain-manifest.json"
    if hf(prov,262144)[0]!=PROVISIONED:raise Refusal("PROVISIONED_MANIFEST")
    driver=mod(W/"build_native_driver_v3.py","driver_v6_preflight")
    tool_identity=driver.validate_toolchain(W/"toolchain/root-reviewed-toolchain-manifest-v1.json",TM,W/"toolchain/root-toolchain-review-v1.json",TR)["observed_versions"]
   print(json.dumps({"status":"PREFLIGHT_PASSED_AWAITING_BUILD","source_candidate_sha256":SOURCE,"execution_review_bound":review_bound,"toolchain_versions":tool_identity,"source_receipt_validated":preflight_source_receipt is not None,"build_executed":False,"lambda_invoked":False},sort_keys=True));return 0
  if not all((x.source_root,x.source_archive,x.source_response,x.source_verification,x.toolchain_root,x.output,x.execution_review,x.execution_review_sha256)):raise Refusal("EXECUTION_ARGS")
  csha=sha((HERE/"candidate-v1.json").read_bytes());review_exec(x.execution_review,x.execution_review_sha256,csha)
  if hf(x.source_archive)!=(ARCHIVE,ARCHIVE_BYTES):raise Refusal("ARCHIVE_IDENTITY")
  verifier=mod(W/"verify_bundle_v2.py","bundle_v6")
  source_receipt=read_source_receipt(verifier,x.source_verification,hf(x.source_verification)[0],inputs)
  verifier.validate_get_response(x.source_response,inputs["source"]["source_archive"])
  driver=mod(W/"build_native_driver_v3.py","driver_v6");checked=driver.inspect_source(x.source_root,S/"candidate-manifest-v2.json",SOURCE,S/"root-source-input-review-v2.json",SRC_REVIEW)
  ov=overlay(x.source_root);prov=Path(x.toolchain_root)/"toolchain-manifest.json"
  if hf(prov,262144)[0]!=PROVISIONED:raise Refusal("PROVISIONED_MANIFEST")
  tool=driver.validate_toolchain(W/"toolchain/root-reviewed-toolchain-manifest-v1.json",TM,W/"toolchain/root-toolchain-review-v1.json",TR)
  built=run(x.source_root,x.output,tool,driver,checked)
  rec={"schema":"hosted-rich-pressure-probe-build-receipt-v1","status":built["status"],"build_executed":True,"source_candidate_sha256":SOURCE,"source_review_sha256":SRC_REVIEW,"source_archive_sha256":ARCHIVE,"probe_derivation_review_sha256":PR_SHA,"toolchain_manifest_sha256":TM,"toolchain_review_sha256":TR,"source_members":checked["path_count"],"source_bytes":checked["path_bytes"],"overlay":ov,"build":built,"campaign_admission":False,"lambda_invoked":False}
  durable_json(Path(x.output)/"probe-build-receipt.json",rec);durable_json(Path(x.output)/"build-terminal.json",{"status":"BUILD_SUCCEEDED_NOT_QUALIFIED","build_executed":True,"utc_ns":time.time_ns(),"elf_sha256":built["elf"]["sha256"]});print(json.dumps(rec,sort_keys=True));return 0
 except Exception as e:
  intent=bool(out and (out/"build-start-intent.json").is_file());started=bool(out and (out/"build-started.json").is_file())
  state="BUILD_STARTED" if started else "BUILD_START_UNCONFIRMED" if intent else "BUILD_NOT_STARTED"
  executed=True if started else None if intent else False
  terminal={"status":"BUILD_FAILED_AFTER_START" if started else "BUILD_START_UNCONFIRMED" if intent else "BUILD_REFUSED_BEFORE_START","reason":type(e).__name__+":"+str(e)[:200],"build_execution_state":state,"build_executed":executed,"lambda_invoked":False,"campaign_admission":False}
  if out and out.is_dir() and not (out/"build-terminal.json").exists():
   try:durable_json(out/"build-terminal.json",terminal)
   except Exception:pass
  print(json.dumps(terminal,sort_keys=True));return 2
if __name__=="__main__":raise SystemExit(main())
