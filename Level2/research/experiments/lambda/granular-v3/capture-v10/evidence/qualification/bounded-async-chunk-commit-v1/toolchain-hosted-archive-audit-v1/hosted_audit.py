#!/usr/bin/env python3
"""Hosted-only fixed-artifact local ZIP audit; outputs at most two MiB of metadata."""
import argparse,hashlib,importlib.util,json,os,pathlib,selectors,signal,subprocess,sys,time
HERE=pathlib.Path(__file__).resolve().parent
BASE=HERE.parent
AUDITOR=BASE/"hosted-native-build-v1/toolchain-provision-v1/artifact-stream-audit-v1/stream_github_toolchain.py"
AUDITOR_SHA="299ee962bfe649c81d381c64ec9f6df3a29811d27519217519ae94e1e8218c38"
EXPECTED=BASE/"hosted-native-build-v1/toolchain-provision-v1/expected-installed-executables-v2.json"
REVIEW=BASE/"hosted-native-build-v1/toolchain-provision-v1/root-provision-recipe-approval-v1.json"
EXPECTED_SHA="eac816c79a24fe09078fa1a9a275a3290532dba4142a4266e8b85225f5dc3e83"
REVIEW_SHA="93a2fc7d467f813e2ffe550631470341cd6476054f2e46e79b31a025c0725ef2"
REPO="Harsh23Kashyap/Odyssey"
RUN=41995213269
ARTIFACT=13399244218
HEAD="065d616e4ecc68e8ec0861197de08e114d7f387d"
ZIP_SIZE=693642301
ZIP_SHA="48d7f488b55b59709255329a9c4a59bfbeee2c0a338ea6d3e644775c0fafad80"
MAX_ZIP=1024**3
MAX_OUTPUT=2*1024**2
class Refusal(Exception):pass
def sha(path):
 h=hashlib.sha256();n=0
 with pathlib.Path(path).open("rb") as f:
  for b in iter(lambda:f.read(1024**2),b""):h.update(b);n+=len(b)
 return h.hexdigest(),n
def stop(p):
 try:os.killpg(p.pid,signal.SIGKILL)
 except ProcessLookupError:pass
 p.wait(timeout=5)
def bounded_gh(args,destination,cap,timeout,deadline):
 if time.monotonic()>=deadline:raise Refusal("JOB_WINDOW_EXHAUSTED")
 p=subprocess.Popen(["gh","api",*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,stdin=subprocess.DEVNULL,start_new_session=True)
 sel=selectors.DefaultSelector();sel.register(p.stdout,selectors.EVENT_READ,"stdout");sel.register(p.stderr,selectors.EVENT_READ,"stderr")
 end=min(deadline,time.monotonic()+timeout);n=0;err=0
 try:
  with pathlib.Path(destination).open("xb") as out:
   while sel.get_map():
    if time.monotonic()>end:raise Refusal("GITHUB_DOWNLOAD_TIMEOUT")
    for key,_ in sel.select(min(0.5,max(0,end-time.monotonic()))):
     b=os.read(key.fileobj.fileno(),65536)
     if not b:sel.unregister(key.fileobj);continue
     if key.data=="stdout":
      n+=len(b)
      if n>cap:raise Refusal("GITHUB_OUTPUT_CAP")
      out.write(b)
     else:
      err+=len(b)
      if err>1024**2:raise Refusal("GITHUB_STDERR_CAP")
   code=p.wait(timeout=max(0.1,end-time.monotonic()))
   if code:raise Refusal("GITHUB_COMMAND_FAILED")
 except BaseException:
  stop(p);raise
 finally:
  sel.close();p.stdout.close();p.stderr.close()
 return n
def metadata(temp,deadline):
 ap=temp/"artifact.json";rp=temp/"run.json"
 bounded_gh(["repos/"+REPO+"/actions/artifacts/"+str(ARTIFACT)],ap,1024**2,30,deadline)
 bounded_gh(["repos/"+REPO+"/actions/runs/"+str(RUN)],rp,1024**2,30,deadline)
 a=json.loads(ap.read_bytes());r=json.loads(rp.read_bytes())
 if a.get("id")!=ARTIFACT or a.get("name")!="hosted-native-toolchain-"+str(RUN) or a.get("size_in_bytes")!=ZIP_SIZE or a.get("expired") is not False or a.get("workflow_run",{}).get("id")!=RUN or a.get("digest")!="sha256:"+ZIP_SHA:raise Refusal("ARTIFACT_METADATA_IDENTITY")
 if r.get("id")!=RUN or r.get("status")!="completed" or r.get("conclusion")!="success" or r.get("head_sha")!=HEAD:raise Refusal("TOOLCHAIN_RUN_IDENTITY")
 return {"run_id":RUN,"artifact_id":ARTIFACT,"head_sha":HEAD,"artifact_sha256":ZIP_SHA,"artifact_bytes":ZIP_SIZE}
def run(args):
 if sys.platform!="linux" or os.uname().machine!="x86_64":raise Refusal("HOSTED_LINUX_X86_REQUIRED")
 started=float(args.start_monotonic)
 if started>time.monotonic() or time.monotonic()-started>950:raise Refusal("JOB_CLOCK_INVALID")
 deadline=started+950
 out=args.output;temp=args.temp
 if out.exists() or temp.exists():raise Refusal("OUTPUT_OR_TEMP_EXISTS")
 out.mkdir(parents=True);temp.mkdir(parents=True)
 if sha(AUDITOR)[0]!=AUDITOR_SHA or sha(REVIEW)[0]!=REVIEW_SHA or sha(EXPECTED)[0]!=EXPECTED_SHA:raise Refusal("AUDITOR_OR_REVIEW_SHA")
 expected=json.loads(EXPECTED.read_bytes());review=json.loads(REVIEW.read_bytes())
 if review.get("status")!="ROOT_APPROVED_HOSTED_NATIVE_TOOLCHAIN_PROVISION" or expected["provision_recipe_sha256"]!=review["recipe_sha256"]:raise Refusal("RECIPE_REVIEW_BINDING")
 identity=metadata(temp,deadline)
 zip_path=temp/"hosted-toolchain.zip"
 bounded_gh(["repos/"+REPO+"/actions/artifacts/"+str(ARTIFACT)+"/zip"],zip_path,MAX_ZIP,120,deadline)
 if sha(zip_path)!=(ZIP_SHA,ZIP_SIZE):raise Refusal("OUTER_ZIP_IDENTITY")
 spec=importlib.util.spec_from_file_location("pinned_stream_auditor",AUDITOR);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
 with zip_path.open("rb") as f:result,saved=mod.inspect_zip(f,expected,deadline,review["archive_pins"])
 result.update(identity);result.update({"schema":"hosted-toolchain-local-zip-audit-v1","auditor_sha256":AUDITOR_SHA,"recipe_review_sha256":REVIEW_SHA,"expected_manifest_sha256":sha(EXPECTED)[0],"local_zip_downloaded_on_hosted_runner_only":True,"lambda_invoked":False,"campaign_admission":False})
 raw=(json.dumps(result,indent=2,sort_keys=True)+"\n").encode()
 if len(raw)+sum(map(len,saved.values()))>MAX_OUTPUT-65536:raise Refusal("OUTPUT_LIMIT")
 for name,b in saved.items():
  p=out/"selected"/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
 (out/"audit.json").write_bytes(raw)
 if args.preserve:
  helper=HERE/"preserve_verified_zip.py"
  if not args.preserver_sha256 or sha(helper)[0]!=args.preserver_sha256:raise Refusal("PRESERVER_REVIEW_REQUIRED")
  if time.monotonic()>=deadline:raise Refusal("PRESERVATION_WINDOW_EXHAUSTED")
  # Helper owns presigned URL validation and sanitized receipt; secrets stay in environment.
  p=subprocess.run([sys.executable,"-B",str(helper),"--archive",str(zip_path),"--audit",str(out/"audit.json"),"--out",str(out/"preservation.json"),"--deadline-monotonic",str(deadline)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=max(0.1,deadline-time.monotonic()))
  if p.returncode:raise Refusal("OPTIONAL_PRESERVATION_FAILED")
 if sum(p.stat().st_size for p in out.rglob("*") if p.is_file())>MAX_OUTPUT:raise Refusal("FINAL_OUTPUT_LIMIT")
 print("HOSTED_TOOLCHAIN_ARCHIVE_AUDIT_VERIFIED_PENDING_ROOT_REVIEW")
def main():
 p=argparse.ArgumentParser();p.add_argument("--temp",type=pathlib.Path,required=True);p.add_argument("--output",type=pathlib.Path,required=True);p.add_argument("--start-monotonic",required=True);p.add_argument("--preserve",action="store_true");p.add_argument("--preserver-sha256");a=p.parse_args()
 try:run(a)
 except Exception as e:
  print("hosted_archive_audit: "+(str(e) if isinstance(e,Refusal) else type(e).__name__),file=sys.stderr);return 2
 return 0
if __name__=="__main__":raise SystemExit(main())
