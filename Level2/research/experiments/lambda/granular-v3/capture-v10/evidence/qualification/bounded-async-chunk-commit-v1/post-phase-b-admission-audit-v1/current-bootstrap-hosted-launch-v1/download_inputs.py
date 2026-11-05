"""Download only pinned qualification inputs; never invoke a query or Lambda."""
import argparse,hashlib,json,os,shutil,subprocess,time,datetime
from pathlib import Path
HERE=Path(__file__).resolve().parent
NAMES={"native-result.zip","native-package.zip","image.tar","overlay.tar.gz","sf1-lineitem.parquet"}
def validate(document):
 rows=document["objects"]
 if len(rows)!=5 or {r["filename"] for r in rows}!=NAMES:
  raise ValueError("EXACT_FIVE_INPUTS_REQUIRED")
 if any(type(r["bytes"]) is not int or r["bytes"]<=0 or len(r["sha256"])!=64 for r in rows):
  raise ValueError("INPUT_IDENTITY_INVALID")
 if document["total_bytes"]!=sum(r["bytes"] for r in rows):
  raise ValueError("INPUT_BYTES_MISMATCH")
 return rows
def digest(path):
 h=hashlib.sha256()
 with path.open("rb") as f:
  for b in iter(lambda:f.read(1024**2),b""):h.update(b)
 return h.hexdigest()
def download(stage,manifest):
 rows=validate(json.loads(manifest.read_text()))
 expiry_value=os.environ.get("CURRENT_BOOTSTRAP_CREDENTIAL_EXPIRY_UTC","")
 try:
  expiry=datetime.datetime.fromisoformat(expiry_value.replace("Z","+00:00"))
  if expiry.tzinfo is None:raise ValueError("naive")
 except (ValueError,TypeError):
  raise ValueError("MISSING_OR_INVALID_CREDENTIAL_EXPIRY") from None
 if (expiry-datetime.datetime.now(datetime.timezone.utc)).total_seconds()<360:
  raise ValueError("CREDENTIAL_LIFETIME_UNDER_360_SECONDS")
 deadline=time.monotonic()+300
 stage=Path(stage)
 if stage.exists() or stage.is_symlink():raise ValueError("EXISTING_STAGE_REQUIRES_RECONCILIATION")
 urls=[]
 for row in rows:
  url=os.environ.get(row["secret"],"")
  if not url.startswith("https://") or any(c in url for c in ('"',"\n","\r")):
   raise ValueError("MISSING_OR_INVALID_SCOPED_URL")
  urls.append(url)
 if shutil.disk_usage(stage.parent).free<3*1024**3:raise ValueError("HOST_DISK_HEADROOM_UNDER_3_GIB")
 stage.mkdir(mode=0o700);incoming=stage/"incoming";incoming.mkdir(mode=0o700)
 observed=[]
 for row,url in zip(rows,urls):
  remaining=deadline-time.monotonic()
  if remaining<=0:raise ValueError("AGGREGATE_DOWNLOAD_DEADLINE_EXHAUSTED")
  target=incoming/row["filename"]
  args=["curl","--config","-","--fail","--silent","--show-error","--location",
    "--proto","=https","--proto-redir","=https","--max-time",str(min(remaining,300)),"--max-filesize",str(row["bytes"]),
    "--retry","0","--output",str(target)]
  result=subprocess.run(args,input=('url = "'+url+'"\n').encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=remaining+5)
  if result.returncode:raise ValueError("SCOPED_INPUT_DOWNLOAD_FAILED:"+row["filename"])
  if target.stat().st_size!=row["bytes"] or digest(target)!=row["sha256"]:
   raise ValueError("INPUT_FULL_SHA_MISMATCH:"+row["filename"])
  observed.append({**{k:row[k] for k in ("filename","bytes","sha256","key")},"expected_etag":row["etag"]})
 proof={"status":"FIVE_FULL_INPUTS_VERIFIED_NOT_EXECUTED","objects":observed,
  "manifest_sha256":digest(manifest),"url_values_persisted":False,"lambda_invoked":False}
 (stage/"download-proof.json").write_text(json.dumps(proof,indent=2)+"\n")
 return proof
if __name__=="__main__":
 parser=argparse.ArgumentParser();parser.add_argument("--stage-root",required=True,type=Path)
 parser.add_argument("--manifest",type=Path,default=HERE/"download-inputs.json");a=parser.parse_args()
 print(download(a.stage_root,a.manifest)["status"])
