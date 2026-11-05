#!/usr/bin/env python3
"""Inactive reviewed native-result ZIP retention route; hosted Linux only."""
import argparse,hashlib,importlib.util,json,os,re,stat,struct,sys,tarfile,time,zipfile
from pathlib import Path,PurePosixPath
HERE=Path(__file__).resolve().parent;BASE=HERE.parent
TRANSPORT=BASE/"toolchain-hosted-archive-audit-v1/preserve_verified_zip.py"
TRANSPORT_SHA="391197d9e8472469cc1ca7b4182a4602c0cfd5707c659468558725b6c6acdc34"
DOWNLOADER=BASE/"toolchain-hosted-archive-audit-v1/hosted_audit.py"
DOWNLOADER_SHA="0ef18331a62bb97824d5e89c643ff927b7187e13539f5e6cdfef48d9d16828d7"
REPO="Harsh23Kashyap/Odyssey"
BUCKET="harsh-lambda-full-v1-356764711652"
PREFIX="campaigns/lambda-granular-v3-capture-r10/qualification/native-results"
MAX_ZIP=4*1024**3
MAX_OUTPUT=2*1024**2
class Refusal(Exception):pass
def sha(path):
 h=hashlib.sha256();n=0
 with Path(path).open("rb") as f:
  for b in iter(lambda:f.read(1024**2),b""):h.update(b);n+=len(b)
 return h.hexdigest(),n
def module(name,path,pin):
 if sha(path)[0]!=pin:raise Refusal("REUSED_IMPLEMENTATION_SHA")
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def validate_contract(c):
 if c.get("execution_authorized") is not True:raise Refusal("DRAFT_NOT_EXECUTABLE")
 if c.get("schema")!="reviewed-native-result-retention-v1" or c.get("repository")!=REPO:raise Refusal("CONTRACT_SCHEMA_OR_REPO")
 if c.get("mode") not in ("build","native-tests") or not isinstance(c.get("run_id"),int) or not isinstance(c.get("artifact_id"),int):raise Refusal("CONTRACT_RUN_ARTIFACT")
 if not isinstance(c.get("artifact_bytes"),int) or not 0<c["artifact_bytes"]<=MAX_ZIP:raise Refusal("CONTRACT_SIZE")
 for key in ("artifact_sha256","head_sha"):
  if not isinstance(c.get(key),str) or re.fullmatch("[0-9a-f]{"+("64" if key=="artifact_sha256" else "40")+"}",c[key]) is None:raise Refusal("CONTRACT_DIGEST")
 if c.get("artifact_name")!="hosted-native-result-"+str(c["run_id"])+"-"+c["mode"]:raise Refusal("CONTRACT_ARTIFACT_NAME")
 if c.get("s3_bucket")!=BUCKET or c.get("s3_key")!=PREFIX+"/run-"+str(c["run_id"])+"/artifact-"+str(c["artifact_id"])+".zip":raise Refusal("CONTRACT_S3_SCOPE")
 if c.get("max_wall_seconds")!=1200 or c.get("campaign_admission") is not False or c.get("lambda_invoked") is not False:raise Refusal("CONTRACT_RESOURCE_OR_SCOPE")
 return c
def elf_prefix(prefix,size):
 if len(prefix)<64 or prefix[:4]!=b"\x7fELF" or prefix[4:6]!=b"\x02\x01":return {"valid_elf":False,"reason":"NOT_ELF64_LITTLE_ENDIAN"}
 machine=int.from_bytes(prefix[18:20],"little");phoff=int.from_bytes(prefix[32:40],"little");entsize=int.from_bytes(prefix[54:56],"little");count=int.from_bytes(prefix[56:58],"little")
 if machine!=62 or entsize<56 or phoff+entsize*count>min(size,len(prefix)):return {"valid_elf":False,"reason":"UNSUPPORTED_MACHINE_OR_HEADER_TABLE"}
 interp=any(int.from_bytes(prefix[phoff+i*entsize:phoff+i*entsize+4],"little")==3 for i in range(count))
 return {"valid_elf":True,"elf_class":"ELF64","machine":"EM_X86_64","endianness":"little","has_pt_interp":interp}
class Hashed:
 def __init__(self,f):self.f=f;self.h=hashlib.sha256();self.n=0
 def read(self,n=-1):
  b=self.f.read(1024**2 if n<0 else min(n,1024**2));self.h.update(b);self.n+=len(b);return b
def inspect_native_zip(path,deadline):
 saved={};omitted=[];elfs=[];ledger=hashlib.sha256();count=0;raw_bytes=0;terminal=None;package=None;tar_identity=None
 with zipfile.ZipFile(path) as z:
  entries=z.infolist();names=[e.filename for e in entries]
  if len(names)!=len(set(names)) or len(names)>32:raise Refusal("ZIP_ENTRY_SET")
  for e in entries:
   p=PurePosixPath(e.filename)
   if p.is_absolute() or len(p.parts)!=1 or "\\" in e.filename or p.name in (".","..") or e.flag_bits&1 or e.file_size>MAX_ZIP:raise Refusal("ZIP_ENTRY_UNSAFE")
   if e.filename.endswith(".json"):
    if e.file_size>512*1024:
     if e.filename!="input-verification.json":raise Refusal("ZIP_METADATA_SIZE")
     omitted.append({"path":e.filename,"availability":"OMITTED_FROM_LOCAL_CACHE","reason":"KNOWN_LARGE_SOURCE_IDENTITY_RECEIPT","uncompressed_bytes":e.file_size,"zip_crc32":format(e.CRC,"08x"),"full_bytes_location":"whole retained artifact ZIP","requires_whole_zip_for_reuse":True})
     continue
    saved["outer/"+e.filename]=z.read(e)
  if "hosted-native-result-package.json" in names:package=json.loads(saved["outer/hosted-native-result-package.json"])
  if "hosted-native-result.tar.gz" in names:
   with z.open("hosted-native-result.tar.gz") as raw:
    stream=Hashed(raw);seen=set()
    with tarfile.open(fileobj=stream,mode="r|gz") as tar:
     for m in tar:
      if time.monotonic()>=deadline:raise Refusal("AUDIT_DEADLINE")
      name=m.name.rstrip("/");p=PurePosixPath(name)
      if p.is_absolute() or "\\" in name or any(x in ("",".","..") for x in name.split("/")) or not p.parts or p.parts[0]!="native-output" or name in seen:raise Refusal("NATIVE_TAR_PATH")
      seen.add(name)
      if len(seen)>100000 or not(m.isdir() or m.isreg()) or m.size>8*1024**3:raise Refusal("NATIVE_TAR_MEMBER")
      if m.isdir():continue
      raw_bytes+=m.size
      if raw_bytes>16*1024**3:raise Refusal("NATIVE_TAR_EXPANSION")
      retain=name in ("native-output/terminal.json","native-output/started.json","native-output/progress.json")
      if retain and m.size>512*1024:raise Refusal("NATIVE_METADATA_SIZE")
      body=tar.extractfile(m);h=hashlib.sha256();n=0;small=bytearray();prefix=bytearray()
      for b in iter(lambda:body.read(1024**2),b""):
       if time.monotonic()>=deadline:raise Refusal("AUDIT_DEADLINE")
       h.update(b);n+=len(b)
       if len(prefix)<65536:prefix.extend(b[:65536-len(prefix)])
       if retain:small.extend(b)
      if n!=m.size:raise Refusal("NATIVE_MEMBER_LENGTH")
      row={"path":name,"bytes":n,"sha256":h.hexdigest(),"mode":m.mode};count+=1;ledger.update((json.dumps(row,sort_keys=True,separators=(",",":"))+"\n").encode())
      if prefix[:4]==b"\x7fELF":elfs.append({**row,**elf_prefix(prefix,n)})
      if retain:saved[name]=bytes(small)
      if sum(map(len,saved.values()))>MAX_OUTPUT-128*1024:raise Refusal("METADATA_TOTAL_LIMIT")
    while stream.read(1024**2):pass
    tar_identity={"sha256":stream.h.hexdigest(),"bytes":stream.n}
   expected=(package or {}).get("archive")
   if expected and (expected.get("sha256"),expected.get("bytes"))!=(tar_identity["sha256"],tar_identity["bytes"]):raise Refusal("PACKAGED_TAR_IDENTITY")
 if "native-output/terminal.json" in saved:terminal=json.loads(saved["native-output/terminal.json"])
 terminal_bindings=[]
 for row in (terminal or {}).get("artifacts",[]):
  absolute=row.get("path","");suffix=absolute.split("/native-output/",1)[-1] if "/native-output/" in absolute else None
  match=next((e for e in elfs if e["path"]=="native-output/"+str(suffix)),None)
  terminal_bindings.append({"role":row.get("role"),"matching_archived_elf":bool(match and (match["sha256"],match["bytes"])==(row.get("sha256"),row.get("bytes")))})
 result={"schema":"native-result-archive-metadata-v1","status":"METADATA_EXTRACTED_NOT_QUALIFICATION_ADMISSION","omitted_metadata_entries":omitted,"terminal_status":(terminal or {}).get("status"),"terminal_availability":"CAPTURED" if terminal else "NOT_CAPTURED","regular_members_hashed":count,"expanded_member_bytes":raw_bytes,"ordered_member_ledger_sha256":ledger.hexdigest(),"elf_identities":elfs,"terminal_artifact_bindings":terminal_bindings,"nested_archive":tar_identity,"package_status":(package or {}).get("status"),"campaign_admission":False,"lambda_invoked":False}
 if len(json.dumps(result).encode())+sum(map(len,saved.values()))>MAX_OUTPUT:raise Refusal("FINAL_METADATA_TOTAL")
 return result,saved
def execute(args):
 raw=args.contract.read_bytes()
 if len(raw)>65536:raise Refusal("CONTRACT_SIZE_LIMIT")
 c=validate_contract(json.loads(raw));reviewraw=args.review.read_bytes()
 if len(reviewraw)>65536 or hashlib.sha256(reviewraw).hexdigest()!=args.review_sha256:raise Refusal("REVIEW_SHA")
 review=json.loads(reviewraw)
 if review.get("status")!="ROOT_APPROVED_NATIVE_RESULT_RETENTION" or review.get("contract_sha256")!=hashlib.sha256(raw).hexdigest():raise Refusal("ROOT_REVIEW_REQUIRED")
 if review.get("runner_sha256")!=sha(__file__)[0]:raise Refusal("RUNNER_REVIEW_SHA")
 if sys.platform!="linux" or os.environ.get("GITHUB_ACTIONS")!="true":raise Refusal("HOSTED_LINUX_ONLY")
 if args.temp.exists() or args.output.exists():raise Refusal("OUTPUT_EXISTS")
 deadline=time.monotonic()+min(c["max_wall_seconds"],1080);args.temp.mkdir(parents=True);args.output.mkdir(parents=True)
 downloader=module("proven_hosted_download",DOWNLOADER,DOWNLOADER_SHA)
 ap=args.temp/"artifact.json";rp=args.temp/"run.json"
 downloader.bounded_gh(["repos/"+REPO+"/actions/artifacts/"+str(c["artifact_id"])],ap,1024**2,30,deadline)
 downloader.bounded_gh(["repos/"+REPO+"/actions/runs/"+str(c["run_id"])],rp,1024**2,30,deadline)
 a=json.loads(ap.read_bytes());r=json.loads(rp.read_bytes())
 if a.get("id")!=c["artifact_id"] or a.get("name")!=c["artifact_name"] or a.get("size_in_bytes")!=c["artifact_bytes"] or a.get("digest")!="sha256:"+c["artifact_sha256"] or a.get("expired") is not False or a.get("workflow_run",{}).get("id")!=c["run_id"] or r.get("status")!="completed" or r.get("head_sha")!=c["head_sha"]:raise Refusal("GITHUB_IDENTITY")
 zip_path=args.temp/"native-result.zip"
 downloader.bounded_gh(["repos/"+REPO+"/actions/artifacts/"+str(c["artifact_id"])+"/zip"],zip_path,c["artifact_bytes"],120,deadline)
 if sha(zip_path)!=(c["artifact_sha256"],c["artifact_bytes"]):raise Refusal("ZIP_IDENTITY")
 transport=module("proven_conditional_put_full_get",TRANSPORT,TRANSPORT_SHA)
 transport.EXPECTED_BYTES=c["artifact_bytes"];transport.EXPECTED_SHA256=c["artifact_sha256"];transport.EXPECTED_S3_PATH="/"+c["s3_key"]
 receipt={**c,"schema":"native-result-retention-receipt-v1","status":"PUT_STARTED","urls_persisted":False}
 out=args.output/"retention.json";transport.write_receipt(out,receipt)
 try:put=transport.put_archive(zip_path,os.environ.get("NATIVE_RESULT_ARCHIVE_PUT_URL"),deadline)
 except transport.PreserveError as e:
  receipt.update(status="PUT_FAILED_OR_UNKNOWN_RECONCILE_ONLY",error_code=e.code);transport.write_receipt(out,receipt,replace=True);raise Refusal("PUT_NOT_ACKNOWLEDGED_NO_RETRY") from None
 receipt.update(status="PUT_ACKNOWLEDGED",put=put);transport.write_receipt(out,receipt,replace=True)
 try:get=transport.verify_get(os.environ.get("NATIVE_RESULT_ARCHIVE_GET_URL"),put,deadline)
 except transport.PreserveError as e:
  receipt.update(status="PUT_ACKNOWLEDGED_GET_FAILED",error_code=e.code);transport.write_receipt(out,receipt,replace=True);raise Refusal("REMOTE_READBACK_FAILED") from None
 receipt.update(status="PRESERVED_FULL_GET_VERIFIED",get=get);transport.write_receipt(out,receipt,replace=True)
 result,saved=inspect_native_zip(zip_path,deadline)
 result.update(run_id=c["run_id"],artifact_id=c["artifact_id"],artifact_sha256=c["artifact_sha256"],artifact_bytes=c["artifact_bytes"],head_sha=c["head_sha"])
 for name,data in saved.items():
  p=args.output/"selected"/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
 (args.output/"metadata.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
 print("NATIVE_RESULT_PRESERVED_METADATA_EXTRACTED_NO_QUALIFICATION_ADMISSION")
def main():
 p=argparse.ArgumentParser();p.add_argument("--contract",type=Path,required=True);p.add_argument("--review",type=Path,required=True);p.add_argument("--review-sha256",required=True);p.add_argument("--temp",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
 try:execute(a)
 except Exception as e:print("native_result_retention: "+(str(e) if isinstance(e,Refusal) else type(e).__name__),file=sys.stderr);return 2
 return 0
if __name__=="__main__":raise SystemExit(main())
