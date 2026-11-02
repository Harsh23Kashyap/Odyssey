#!/usr/bin/env python3
"""Run one local-mock canonical bootstrap under the pinned AL2023 image."""
import hashlib,json,os,pathlib,shutil,subprocess,sys,tarfile,time,uuid
FIXTURE_SHA=sys.argv[1]; BUNDLE_SHA=sys.argv[2]; OVERLAY_SHA=sys.argv[3]
INPUT=pathlib.Path("/mnt/qual-input"); BUNDLE_IN=pathlib.Path("/mnt/qual-bundle")
OUTPUT=pathlib.Path("/mnt/qual-output"); TOOLS=pathlib.Path("/mnt/qual-tools")
IMAGE_ROOT=pathlib.Path("/mnt/qual-images"); OVERLAY_IN=pathlib.Path("/mnt/qual-overlay")
IMAGE_SHA="36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091"
IMAGE_ID="sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa"
IMAGE_ARCHIVE=IMAGE_ROOT/"provided-al2023-linux-amd64-v1.tar"
STATE=pathlib.Path("/var/lib/repaired-instrument-linux-al2023-v2")
WORK=STATE/"work"; RESULTS=STATE/"results"; RUN="al2023-full-bootstrap-"+str(uuid.uuid4())
def sha(p):
 h=hashlib.sha256()
 with pathlib.Path(p).open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
def verify(root,name,pin):
 root=pathlib.Path(root).resolve(strict=True); p=root/name
 raw=p.read_bytes()
 if sha(p)!=pin:raise ValueError("manifest pin mismatch: "+name)
 m=json.loads(raw); rows=m.get("files")
 if not isinstance(rows,list) or len(rows)>100000:raise ValueError("invalid manifest")
 for r in rows:
  rel=pathlib.PurePosixPath(r["path"])
  if rel.is_absolute() or ".." in rel.parts:raise ValueError("unsafe manifest path")
  x=root
  for part in rel.parts:
   x=x/part
   if x.is_symlink():raise ValueError("manifest path crosses symlink: "+str(rel))
  if not x.is_file() or x.stat().st_size!=r["bytes"] or sha(x)!=r["sha256"]:raise ValueError("manifest member mismatch: "+str(rel))
 listed={r["path"] for r in rows}|{name}
 actual={x.relative_to(root).as_posix() for x in root.rglob("*") if x.is_file() and not x.is_symlink()}
 allowed_extra={"stage-done.json"} if name=="preparation-manifest.json" else set()
 if actual-listed!=allowed_extra or listed-actual:raise ValueError("manifest file set mismatch: "+name)
 return m
def run(argv,**kw):
 try:return subprocess.run(argv,check=True,**kw)
 except subprocess.CalledProcessError as error:
  if RESULTS.is_dir():
   name='failed-subprocess-'+str(time.time_ns())
   (RESULTS/(name+'.stderr.log')).write_text(str(error.stderr or '')[:1024*1024])
   (RESULTS/(name+'.stdout.log')).write_text(str(error.stdout or '')[:1024*1024])
  raise
def prepare_runtime_directories(work, chown=None):
 if chown is None: chown=os.chown
 work=pathlib.Path(work)
 output=work/"output"; scratch=work/"scratch"
 output.mkdir()
 scratch.mkdir(exist_ok=True)
 for path in (output,scratch):
  chown(path,65534,65534);os.chmod(path,0o755)
 return output,scratch
def copy_fixture_outputs(source,destination):
 source=pathlib.Path(source);destination=pathlib.Path(destination)
 if source.is_symlink() or not source.is_dir():raise ValueError("fixture output root is not a regular directory")
 for item in source.rglob("*"):
  if item.is_symlink():raise ValueError("fixture output contains symlink")
 for item in source.iterdir():
  target=destination/item.name
  if target.exists() or target.is_symlink():raise ValueError("duplicate output artifact")
  if item.is_dir():shutil.copytree(item,target)
  elif item.is_file():shutil.copy2(item,target)
  else:raise ValueError("fixture output contains unsupported file type")
def main():
 if WORK.exists() or RESULTS.exists():raise SystemExit("preserve existing AL2023 run state; unique version required")
 if sha(IMAGE_ARCHIVE)!=IMAGE_SHA:raise SystemExit("pinned AL2023 image archive SHA mismatch")
 verify(INPUT,"preparation-manifest.json",FIXTURE_SHA)
 verify(BUNDLE_IN,"selected-files.sha256.json",BUNDLE_SHA)
 staged=json.loads((INPUT/"stage-done.json").read_text())
 if staged.get("status")!="STAGED_NOT_LAUNCHED" or staged.get("fixture_manifest_sha256")!=FIXTURE_SHA or staged.get("bundle_manifest_sha256")!=BUNDLE_SHA or staged.get("main_admission") is not False:
  raise SystemExit("stage completion receipt does not bind selected manifests")
 om=OVERLAY_IN/"overlay-files.sha256.json"
 if sha(om)!=OVERLAY_SHA:raise SystemExit("Python overlay manifest pin mismatch")
 WORK.mkdir(parents=True,mode=0o700);RESULTS.mkdir(mode=0o700);OUTPUT.mkdir(parents=True,exist_ok=True)
 fixture=WORK/"fixture";bundle=WORK/"bundle";overlay=WORK/"python-overlay"
 shutil.copytree(INPUT,fixture);shutil.copytree(BUNDLE_IN,bundle);shutil.copytree(OVERLAY_IN,overlay)
 verify(fixture,"preparation-manifest.json",FIXTURE_SHA);verify(bundle,"selected-files.sha256.json",BUNDLE_SHA)
 if sha(overlay/"overlay-files.sha256.json")!=OVERLAY_SHA:raise SystemExit("copied overlay manifest mismatch")
 os.chmod(overlay,0o755)
 archive=WORK/"al2023-image.tar";shutil.copyfile(IMAGE_ARCHIVE,archive)
 if sha(archive)!=IMAGE_SHA:raise SystemExit("copied image archive mismatch")
 loaded=run(["docker","load","--input",str(archive)],text=True,capture_output=True).stdout
 (RESULTS/"docker-load.stdout.log").write_text(loaded)
 image_id=next((line.split(": ",1)[1] for line in loaded.splitlines() if line.startswith("Loaded image ID: ")),None)
 if image_id!=IMAGE_ID:raise SystemExit("AL2023 image ID mismatch")
 inspect=run(["docker","image","inspect","--format","{{.Id}} {{.Architecture}} {{.Os}}",image_id],text=True,capture_output=True).stdout.strip()
 (RESULTS/"docker-image-inspect.txt").write_text(inspect+"\n")
 if inspect!=IMAGE_ID+" amd64 linux":raise SystemExit("Docker image inspect mismatch")
 for p in (bundle/"binaries").iterdir():
  if p.is_file():p.chmod(p.stat().st_mode|0o111)
 for p in (fixture,bundle,RESULTS):
  for x in [p,*p.rglob("*")]:
   try:os.chown(x,65534,65534)
   except PermissionError:raise
   if x.is_dir():os.chmod(x,0o755)
 tls=WORK/"scratch/full-bootstrap-fixture";tls.mkdir(parents=True)
 os.chown(WORK/"scratch",65534,65534);os.chmod(WORK/"scratch",0o755)
 os.chown(tls,65534,65534);os.chmod(tls,0o755)
 (RESULTS/"outer-openssl-version.txt").write_text(run(["openssl","version"],text=True,capture_output=True).stdout)
 run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=127.0.0.1",
      "-addext","subjectAltName=IP:127.0.0.1,DNS:localhost","-addext","basicConstraints=critical,CA:FALSE",
      "-addext","extendedKeyUsage=serverAuth","-keyout",str(tls/"key.pem"),"-out",str(tls/"cert.pem")],
     stdout=subprocess.DEVNULL,stderr=(RESULTS/"tls-generation.stderr.log").open("wb"),timeout=30)
 os.chown(tls/"key.pem",65534,65534);os.chown(tls/"cert.pem",65534,65534)
 os.chmod(tls/"key.pem",0o600);os.chmod(tls/"cert.pem",0o644)
 profile=run(["openssl","x509","-in",str(tls/"cert.pem"),"-noout","-text"],text=True,capture_output=True).stdout
 for claim in ("Public-Key: (2048 bit)","IP Address:127.0.0.1","DNS:localhost","CA:FALSE","TLS Web Server Authentication"):
  if claim not in profile:raise SystemExit("test certificate profile mismatch: "+claim)
 env={k:v for k,v in os.environ.items() if k not in ("PYTHONHOME","LD_LIBRARY_PATH")}
 pair=run([sys.executable,"-c","import ssl; c=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.load_cert_chain("+repr(str(tls/"cert.pem"))+","+repr(str(tls/"key.pem"))+"); print(ssl.OPENSSL_VERSION)"],env=env,text=True,capture_output=True).stdout
 (RESULTS/"test-tls-pair-validation.txt").write_text(pair)
 env_pre={**os.environ,"AL2023_OVERLAY_MANIFEST_SHA256":OVERLAY_SHA}
 pre=run(["docker","run","--rm","--pull=never","--platform=linux/amd64","--network=none","--read-only",
          "--memory=256m","--memory-swap=256m","--cpus=1","--pids-limit=64","--cap-drop=ALL","--security-opt=no-new-privileges","--user","65534:65534",
          "--mount",f"type=bind,src={overlay},dst=/var/lang,readonly","--mount",f"type=bind,src={bundle},dst=/bundle,readonly",
          "--mount",f"type=bind,src={RESULTS},dst=/output","--mount",f"type=bind,src={TOOLS},dst=/tools,readonly",
          "--env","PYTHONHOME=/var/lang","--env","LD_LIBRARY_PATH=/var/lang/lib","--env",f"AL2023_OVERLAY_MANIFEST_SHA256={OVERLAY_SHA}",
          "--entrypoint","/var/lang/bin/python3.12",image_id,"/tools/al2023_target_preflight.py","/bundle","/output"],
         text=True,capture_output=True)
 (RESULTS/"target-preflight.stdout.log").write_text(pre.stdout)
 (RESULTS/"target-preflight.stderr.log").write_text(pre.stderr)
 fixture_dir=WORK/"fixture"; output,scratch=prepare_runtime_directories(WORK)
 command=["docker","run","--rm","--name","repaired-instrument-"+uuid.uuid4().hex,"--pull=never","--platform=linux/amd64","--network=none","--read-only",
 "--memory=768m","--memory-swap=768m","--cpus=2","--pids-limit=96","--cap-drop=ALL","--security-opt=no-new-privileges","--user","65534:65534",
 "--add-host=sandbox.localdomain:127.0.0.1",
 "--env","PYTHONHOME=/var/lang","--env","PYTHONPATH=/sources/python","--env","LD_LIBRARY_PATH=/var/lang/lib","--env","PYTHONDONTWRITEBYTECODE=1",
 "--env","SSL_CERT_FILE=/fixture-tls/cert.pem","--mount",f"type=bind,src={bundle/'source'},dst=/sources,readonly",
 "--mount",f"type=bind,src={fixture_dir},dst=/fixture,readonly","--mount",f"type=bind,src={fixture_dir/'input'},dst=/input,readonly",
 "--mount",f"type=bind,src={scratch},dst=/tmp","--mount",f"type=bind,src={output},dst=/output",
 "--mount",f"type=bind,src={bundle/'binaries/telemetry-extension'},dst=/opt/granular-telemetry/telemetry-extension,readonly",
 "--mount",f"type=bind,src={tls},dst=/fixture-tls,readonly","--mount",f"type=bind,src={overlay},dst=/var/lang,readonly",
 "--entrypoint","/bin/sh",image_id,"-euc","exec /var/lang/bin/python3.12 /fixture/full_bootstrap_container.py --plan /fixture/fixture-plan.json --input /input/lineitem.parquet --output /output --tls-cert /fixture-tls/cert.pem --tls-key /fixture-tls/key.pem"]
 container=command[command.index("--name")+1]
 p=subprocess.Popen(command,stdout=(RESULTS/"container.stdout.log").open("wb"),stderr=(RESULTS/"container.stderr.log").open("wb"))
 try: rc=p.wait(timeout=600)
 except subprocess.TimeoutExpired:
  cleanup=subprocess.run(["timeout","--signal=TERM","--kill-after=5s","15s","docker","rm","--force",container],text=True,capture_output=True)
  (RESULTS/"container-timeout-cleanup.json").write_text(json.dumps({"required":True,"docker_rm_exit_code":cleanup.returncode,"stderr":cleanup.stderr[-1024:]},sort_keys=True)+"\n")
  try:rc=p.wait(timeout=15)
  except subprocess.TimeoutExpired:p.kill();rc=p.wait(timeout=5)
  rc=124
 (RESULTS/"container-exit-code.txt").write_text(str(rc)+"\n")
 copy_fixture_outputs(output,RESULTS)
 (tls/"key.pem").unlink(missing_ok=True)
 # Record result status; raw evidence remains in the VM overlay if archive fails.
 status={"schema_version":1,"status":"FULL_BOOTSTRAP_CONTAINER_SUCCEEDED" if rc==0 else "FULL_BOOTSTRAP_CONTAINER_FAILED","guest_exit_code":rc,"container_image_id":image_id,"scope":"AL2023 local-mock actual Q6 bootstrap; not Lambda memory admission"}
 (RESULTS/"run-receipt.json").write_text(json.dumps(status,indent=2,sort_keys=True)+"\n")
 size=sum(x.stat().st_size for x in RESULTS.rglob("*") if x.is_file())
 if size>16*1024**3:raise SystemExit("raw results exceed 16 GiB archive cap; retained in overlay")
 arc=OUTPUT/(RUN+".tar.gz.partial")
 with tarfile.open(arc,"w:gz") as t:t.add(RESULTS,arcname=".")
 final=OUTPUT/(RUN+".tar.gz");arc.replace(final)
 digest=sha(final)
 (OUTPUT/(RUN+".receipt.json")).write_text(json.dumps({"schema_version":1,"status":"RESULTS_ARCHIVED","archive":final.name,"archive_bytes":final.stat().st_size,"archive_sha256":digest,"guest_exit_code":rc,"classification":"AL2023_FULL_BOOTSTRAP_LOCAL_MOCK_ONLY_NOT_ADMISSION"},indent=2,sort_keys=True)+"\n")
 raise SystemExit(rc)
if __name__=="__main__":
 try:main()
 except BaseException as error:
  successful_exit=isinstance(error,SystemExit) and error.code in (0,None)
  if not successful_exit and RESULTS.is_dir() and not (OUTPUT/(RUN+".receipt.json")).exists():
   failure={"status":"FIXTURE_SETUP_OR_EXECUTION_EXCEPTION","error_type":type(error).__name__,"message":str(error)[:4096],"query_success":None,"qualification_claimed":False}
   (RESULTS/"early-failure.json").write_text(json.dumps(failure,indent=2)+"\n")
   total=sum(p.stat().st_size for p in RESULTS.rglob("*") if p.is_file())
   if total<=32*1024**2:
    shutil.copytree(RESULTS,OUTPUT/(RUN+"-partial-results"))
  raise
 finally:subprocess.run(["sync"],check=False)
