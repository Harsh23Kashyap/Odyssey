"""Run the exact current worker against local runtime/S3 mocks in isolated AL2023."""
import hashlib,json,os,shutil,subprocess,time,uuid
from pathlib import Path
HERE=Path(__file__).resolve().parent
REQUEST_SHA="6d9d72502ec0ca26f8a1176b409d4e9b19d689c3193197b9826ff15c5f8d6e37"
def sha(p):
 h=hashlib.sha256()
 with Path(p).open("rb") as f:
  for b in iter(lambda:f.read(1024**2),b""):h.update(b)
 return h.hexdigest()
def save(path,value):path.write_text(json.dumps(value,indent=2,sort_keys=True)+"\n")
def size(root):
 total=0
 for p in root.rglob("*"):
  if p.is_symlink():raise ValueError("RESULT_SYMLINK")
  try:
   if p.is_file():total+=p.stat().st_size
  except FileNotFoundError:pass
 return total
def scan_private_material(root,quarantine,key_material=None):
 markers=[x+ending for x in (b"-----BEGIN PRIVATE KEY-----",b"-----BEGIN RSA PRIVATE KEY-----",b"-----BEGIN EC PRIVATE KEY-----") for ending in (bytes([10]),bytes([13,10]))]
 if key_material:
  if len(key_material)>8192:raise ValueError("TEST_TLS_KEY_SIZE_CAP")
  markers.extend([key_material,key_material.replace(bytes([10]),bytes([92,110]))])
 tail_size=max(map(len,markers))+1
 found=[];count=0;total=0
 for p in sorted(root.rglob("*")):
  if p.is_symlink():raise ValueError("RESULT_SYMLINK")
  if not p.is_file():continue
  count+=1;hit=False;tail=b""
  with p.open("rb") as f:
   for b in iter(lambda:f.read(65536),b""):
    total+=len(b);joined=tail+b
    if any(marker in joined for marker in markers):hit=True
    tail=joined[-tail_size:]
  if hit:
   rel=p.relative_to(root);dest=quarantine/rel;dest.parent.mkdir(parents=True,exist_ok=True)
   shutil.move(str(p),str(dest));found.append(str(rel))
 return {"availability":"MEASURED","criterion":"PEM header plus newline, and exact generated test-key bytes/raw JSON-escaped form when available","found":bool(found),"quarantined_paths":found,"files_scanned":count,"bytes_scanned":total}
def checked(argv,result,label,timeout=60):
 with (result/(label+".stdout.log")).open("wb") as out,(result/(label+".stderr.log")).open("wb") as err:
  r=subprocess.run(argv,stdout=out,stderr=err,timeout=timeout,check=False)
 if r.returncode:raise ValueError("HOST_COMMAND_FAILED:"+label+":"+str(r.returncode))
def command(image,bundle,overlay,fixture,scratch,result,tls,name):
 return ["docker","run","--rm","--name",name,"--pull=never","--platform=linux/amd64",
 "--network=none","--read-only","--memory=768m","--memory-swap=768m","--cpus=2",
 "--pids-limit=96","--cap-drop=ALL","--security-opt=no-new-privileges","--user","65534:65534",
 "--add-host=sandbox.localdomain:127.0.0.1",
 "--env","PYTHONHOME=/var/lang","--env","PYTHONPATH=/sources/python","--env","LD_LIBRARY_PATH=/var/lang/lib",
 "--env","PYTHONDONTWRITEBYTECODE=1","--env","SSL_CERT_FILE=/fixture-tls/cert.pem",
 "--mount",f"type=bind,src={bundle/'source'},dst=/sources,readonly",
 "--mount",f"type=bind,src={fixture},dst=/fixture,readonly",
 "--mount",f"type=bind,src={fixture/'input'},dst=/input,readonly",
 "--mount",f"type=bind,src={scratch},dst=/tmp",
 "--mount",f"type=bind,src={result},dst=/output",
 "--mount",f"type=bind,src={bundle/'binaries/telemetry-extension'},dst=/opt/granular-telemetry/telemetry-extension,readonly",
 "--mount",f"type=bind,src={tls},dst=/fixture-tls,readonly",
 "--mount",f"type=bind,src={overlay},dst=/var/lang,readonly",
 "--entrypoint","/var/lang/bin/python3.12",image,"/fixture/full_bootstrap_container.py",
 "--plan","/fixture/fixture-plan.json","--input","/input/lineitem.parquet","--output","/output",
 "--tls-cert","/fixture-tls/cert.pem","--tls-key","/fixture-tls/key.pem"]
def execute(stage,source,doc,review):
 import stage_runtime_inputs
 start=time.monotonic();result=stage/"results";result.mkdir(exist_ok=True)
 name="granular-current-bootstrap-"+uuid.uuid4().hex
 status={"schema":"current-native-bootstrap-execution-v1","status":"STARTED","scope":"LOCAL_ACTUAL_BOOTSTRAP_FULL_TRACE_ONLY",
 "lambda_invoked":False,"campaign_admission":False,"query_started":False,"query_success":None,
 "source_freeze_sha256":doc["source_freeze"]["sha256"],"build_manifest_sha256":doc["source_freeze"]["build_manifest_sha256"],
 "combined_memory_admitted":False,"physical_rss_hard_cap":False}
 save(result/"execution.json",status)
 tls=None;proc=None
 try:
  layout=stage_runtime_inputs.stage(stage,source,doc)
  shutil.copyfile(Path(layout["receipt"]),result/"runtime-staging-receipt.json")
  shutil.copyfile(stage/"download-proof.json",result/"download-proof.json")
  shutil.copyfile(stage/"source-bundle/selected-files.sha256.json",result/"source-bundle-manifest.json")
  save(result/"execution-review.json",review)
  for row in review["files"]:
   if row["path"].endswith(".py"):
    dest=result/"qualification-sources"/row["path"];dest.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(source/row["path"],dest)

  bundle=Path(layout["bundle"]);overlay=Path(layout["overlay"])
  runtime=stage/"runtime";fixture=runtime/"fixture";fixture.mkdir()
  inputs=fixture/"input";inputs.mkdir()
  for name_ in ("bootstrap","telemetry-extension","telemetry-limit-launcher","musl-COPYRIGHT.txt"):
   shutil.copyfile(bundle/"binaries"/name_,inputs/name_);(inputs/name_).chmod(0o644 if name_.endswith(".txt") else 0o755)
  # The data identity was fully verified by both download and extraction preflight.
  shutil.copyfile(Path(layout["input"]),inputs/"lineitem.parquet")
  request_path=HERE/"current-request-v1.json"
  if sha(request_path)!=REQUEST_SHA:raise ValueError("CURRENT_REQUEST_CHANGED")
  request=json.loads(request_path.read_text());build=json.loads((bundle/"build-identities/canonical-build-manifest.json").read_text())
  if request["expected_identities"]["build"]!=build["package_sha256"] or request["expected_identities"]["telemetry"]!=build["telemetry_layer_sha256"] or request["trace_enabled"] is not True:raise ValueError("REQUEST_CURRENT_FULL_TRACE_BINDING")
  plan={"schema_version":1,"scope":"HOST_ONLY_CURRENT_ACTUAL_BOOTSTRAP","request":request,
   "request_id":"fixture-current-bootstrap-request-v1","source_freeze_sha256":doc["source_freeze"]["sha256"],
   "build_manifest_sha256":doc["source_freeze"]["build_manifest_sha256"],"memory_is_lambda_prediction":False,
   "container_memory_bytes":768*1024**2,"worker_fixed_heap_bytes":16*1024**2,"helper_address_space_limit_bytes":40*1024**2}
  save(fixture/"fixture-plan.json",plan);save(result/"fixture-plan.json",plan)
  shutil.copyfile(source/doc["fixture"]["container_runtime_template"],fixture/"full_bootstrap_container.py")
  # Test TLS key is outside the results tree and is removed during finalization.
  scratch=runtime/"scratch";scratch.mkdir();tls=runtime/"tls";tls.mkdir()
  for d in (scratch,tls,result):os.chown(d,65534,65534);d.chmod(0o755)
  checked(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=127.0.0.1",
   "-addext","subjectAltName=IP:127.0.0.1,DNS:localhost","-addext","basicConstraints=critical,CA:FALSE",
   "-addext","extendedKeyUsage=serverAuth","-keyout",str(tls/"key.pem"),"-out",str(tls/"cert.pem")],result,"tls-generation",30)
  for n,mode in (("key.pem",0o600),("cert.pem",0o644)):
   os.chown(tls/n,65534,65534);(tls/n).chmod(mode)
  checked(["docker","load","--input",str(layout["image"])],result,"image-load",120)
  image=doc["fixture"]["docker_image_id"]
  r=subprocess.run(["docker","image","inspect","--format","{{.Id}} {{.Architecture}} {{.Os}}",image],capture_output=True,text=True,timeout=30)
  if r.returncode or r.stdout.strip()!=image+" amd64 linux":raise ValueError("LOADED_IMAGE_IDENTITY_MISMATCH")
  (result/"image-identity.txt").write_text(r.stdout)
  tools=source/"evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-preparer"
  pre=["docker","run","--rm","--name",name+"-preflight","--pull=never","--platform=linux/amd64","--network=none","--read-only",
   "--memory=256m","--memory-swap=256m","--cpus=1","--pids-limit=64","--cap-drop=ALL","--security-opt=no-new-privileges","--user","65534:65534",
   "--mount",f"type=bind,src={overlay},dst=/var/lang,readonly","--mount",f"type=bind,src={bundle},dst=/bundle,readonly",
   "--mount",f"type=bind,src={result},dst=/output","--mount",f"type=bind,src={tools},dst=/tools,readonly",
   "--env","PYTHONHOME=/var/lang","--env","LD_LIBRARY_PATH=/var/lang/lib","--env","AL2023_OVERLAY_MANIFEST_SHA256=44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04",
   "--entrypoint","/var/lang/bin/python3.12",image,"/tools/al2023_target_preflight.py","/bundle","/output"]
  checked(pre,result,"target-preflight",120)
  argv=command(image,bundle,overlay,fixture,scratch,result,tls,name)
  save(result/"container-command.json",{"argv":argv,"real_aws_credentials_passed":False})
  status["query_launch_attempted"]=True;status["query_started"]=None;status["status"]="RUNNING";save(result/"execution.json",status)
  with (result/"container.stdout.log").open("wb") as out,(result/"container.stderr.log").open("wb") as err:
   proc=subprocess.Popen(argv,stdout=out,stderr=err)
   query_start=time.monotonic()
   while proc.poll() is None:
    elapsed=time.monotonic()-start
    if elapsed>doc["hosted_limits"]["runner_deadline_seconds"]:raise TimeoutError("RUNNER_DEADLINE")
    if time.monotonic()-query_start>600:raise TimeoutError("FIXTURE_DEADLINE")
    if size(result)>doc["hosted_limits"]["result_bytes_cap"]:raise ValueError("RESULT_THRESHOLD_EXCEEDED_PARTIAL_RETAINED")
    if shutil.disk_usage(stage).free<1024**3:raise ValueError("HOST_DISK_HEADROOM_UNDER_1_GIB")
    time.sleep(0.25)
  status["container_exit_code"]=proc.returncode
  if proc.returncode:raise ValueError("ACTUAL_BOOTSTRAP_CONTAINER_FAILED")
  final=json.loads((result/"fixture-status.json").read_text())
  if final.get("status")!="SUCCEEDED":raise ValueError("FIXTURE_TERMINAL_SUCCESS_MISSING")
  receipt=final.get("helper_receipt",{})
  if receipt.get("status")!="COMPLETE" or any(receipt.get(k) is not True for k in ("trace_complete","resources_complete","archive_complete","final_workspace_cleanup")) or final.get("extension_exit_code")!=0:raise ValueError("CAPTURE_COMPLETENESS_OR_HELPER_TEARDOWN_FAILED")
  response=json.loads((result/"runtime-response.json").read_text())
  if response.get("query_success") is not True or response.get("correctness_success") is not True:raise ValueError("ACTUAL_QUERY_CORRECTNESS_FAILED")
  if size(result)>doc["hosted_limits"]["result_bytes_cap"]:raise ValueError("RESULT_THRESHOLD_EXCEEDED_PARTIAL_RETAINED")
  status.update(status="ACTUAL_BOOTSTRAP_FULL_TRACE_FIXTURE_SUCCEEDED_NOT_ADMISSION",query_started=True,query_success=True,correctness_success=True)
 except BaseException as error:
  status.update(status="FAILED_RETAINED",error={"type":type(error).__name__,"message":str(error)[:2048]},
    capture_availability="PARTIAL_OR_UNAVAILABLE_SEE_RAW_RESULTS")
  raise
 finally:
  cleanup_rows=[]
  for owned_name in (name+"-preflight",name):
   try:
    cleanup=subprocess.run(["docker","rm","--force",owned_name],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30,check=False)
    inspect=subprocess.run(["docker","container","inspect",owned_name],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15,check=False)
    message=getattr(inspect,"stderr",b"")
    absent=inspect.returncode!=0 and (b"No such object" in message or b"No such container" in message)
    cleanup_rows.append({"name":owned_name,"exit_code":cleanup.returncode,"confirmed_absent":absent})
   except (OSError,subprocess.TimeoutExpired) as error:
    cleanup_rows.append({"name":owned_name,"error_type":type(error).__name__})

  if proc is not None and proc.poll() is None:
   try:proc.wait(timeout=10)
   except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
  key_deleted=True;key_material=None
  if tls is not None:
   try:
    if (tls/"key.pem").is_file() and (tls/"key.pem").stat().st_size<=8192:key_material=(tls/"key.pem").read_bytes()
    (tls/"key.pem").unlink(missing_ok=True);key_deleted=not (tls/"key.pem").exists()
   except OSError:key_deleted=False
  scan=scan_private_material(result,stage/"quarantined-private-material",key_material)

  status["elapsed_seconds"]=time.monotonic()-start
  status["test_private_key_deleted"]=key_deleted
  status["private_material_scan"]=scan
  status["cleanup_owned_containers"]=cleanup_rows
  cleanup_complete=all(row.get("confirmed_absent") is True for row in cleanup_rows)
  status["cleanup_complete"]=cleanup_complete
  if not cleanup_complete or not key_deleted or scan["found"]:
   status.update(status="FAILED_RETAINED",finalization_error="CLEANUP_OR_PRIVATE_MATERIAL_CHECK_FAILED")
  status["result_bytes_at_finalization"]=size(result)
  save(result/"execution.json",status)
 if status["status"]!="ACTUAL_BOOTSTRAP_FULL_TRACE_FIXTURE_SUCCEEDED_NOT_ADMISSION":raise ValueError("FINALIZATION_NOT_VERIFIED")
 return status
