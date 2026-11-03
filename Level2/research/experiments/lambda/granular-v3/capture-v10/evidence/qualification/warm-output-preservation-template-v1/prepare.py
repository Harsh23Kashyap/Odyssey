"""Create a full member inventory for an explicitly selected WARM output."""
from __future__ import annotations
import argparse, hashlib, json, os, re, stat, sys, time, uuid
from pathlib import Path
import scope

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
INTENTS=HERE/"intents"
MAX_FILES=600
MAX_BYTES=512*1024**2

def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
 return h.hexdigest()

def read_manifest(source):
 path=source/"artifact-hashes.tsv"
 if path.is_symlink() or not path.is_file() or path.stat().st_size>4*1024**2:
  raise ValueError("LEGACY_HASH_MANIFEST_MISSING_OR_UNSAFE")
 rows={}
 for line in path.read_text().splitlines():
  parts=line.split("  ",1)
  if len(parts)!=2 or not re.fullmatch(r"[0-9a-f]{64}",parts[0]):raise ValueError("LEGACY_HASH_ROW")
  raw=parts[1]
  if not raw.startswith("./") or raw=="./":raise ValueError("LEGACY_HASH_PATH")
  rel=raw[2:];p=Path(rel)
  if p.is_absolute() or ".." in p.parts or p.as_posix()!=rel or rel in rows:raise ValueError("LEGACY_HASH_PATH")
  rows[rel]=parts[0]
 if not rows:raise ValueError("LEGACY_HASH_MANIFEST_EMPTY")
 return path,rows

def durable_json(path,value):
 path=Path(path);fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,"w") as f:
  json.dump(value,f,indent=2,sort_keys=True);f.write("\n");f.flush();os.fsync(f.fileno())
 dfd=os.open(path.parent,os.O_RDONLY)
 try:os.fsync(dfd)
 finally:os.close(dfd)

def prepare(run_id,host_action,fixture_sha256,selected_scope="none"):
 if not scope.ACTION_RE.fullmatch(host_action):raise ValueError("HOST_ACTION")
 host_action_sha=scope.validate_host_action(ROOT,run_id,host_action)
 if not scope.HEX64.fullmatch(fixture_sha256):raise ValueError("FIXTURE_SHA")
 source=scope.expected_output(ROOT,run_id)
 scenario_id=scope.RUN_RE.fullmatch(run_id).group("scenario")
 legacy_path,legacy=read_manifest(source)
 paths=list(source.rglob("*"))
 if any(p.is_symlink() for p in paths):raise ValueError("SOURCE_SYMLINK")
 files=sorted((p for p in paths if p.is_file()),key=lambda p:p.relative_to(source).as_posix())
 names={p.relative_to(source).as_posix() for p in files}
 required=set(legacy)|{"artifact-hashes.tsv","results-copy-status.json"}
 if names!=required:raise ValueError("SOURCE_FILE_SET_VS_LEGACY_MANIFEST")
 source_st=source.lstat()
 rows=[];total=0
 for p in files:
  rel=p.relative_to(source).as_posix();before=p.lstat()
  if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1:raise ValueError("SOURCE_MEMBER_TYPE_OR_LINK:"+rel)
  digest=sha(p);after=p.lstat()
  fields=(before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_mode&0o777)
  after_fields=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_mode&0o777)
  if fields!=after_fields:raise ValueError("SOURCE_CHANGED_WHILE_HASHING:"+rel)
  if rel in legacy and legacy[rel]!=digest:raise ValueError("LEGACY_FILE_SHA_MISMATCH:"+rel)
  rows.append({"path":rel,"bytes":before.st_size,"sha256":digest,"mode":before.st_mode&0o777,
   "dev":before.st_dev,"inode":before.st_ino,"mtime_ns":before.st_mtime_ns})
  total+=before.st_size
  if total>MAX_BYTES:raise ValueError("SOURCE_BYTE_CAP")
 if len(rows)>MAX_FILES:
  raise ValueError("SOURCE_INVENTORY_BOUND")
 selected=scope.selected_members(rows,selected_scope,scenario_id)
 scope.verify_selected_content(source,rows,selected_scope,scenario_id)
 if selected_scope!="none" and sum(r["bytes"] for r in selected)<=0:
  raise ValueError("SELECTED_SCOPE_EMPTY")
 report=source/f"scenario/{scenario_id}/capture/report.json"
 try:report_json=json.loads(report.read_text())
 except Exception as error:raise ValueError("MATRIX_REPORT_INVALID") from error
 if report_json.get("fixture_sha256")!=fixture_sha256:raise ValueError("SOURCE_FIXTURE_HASH_MISMATCH")
 receipts=[]
 for category,rel in scope._required_terminal_paths(scenario_id).items():
  receipt_path=source/rel
  scope._verify_terminal_member(source,scenario_id,rel)
  receipts.append({"category":category,"path":rel,"sha256":sha(receipt_path)})
 manifest={"namespace":scope.NAMESPACE,"scenario_id":scenario_id,"run_id":run_id,
  "source_rel":source.relative_to(ROOT).as_posix(),"host_action":host_action,
  "host_action_receipt_sha256":host_action_sha,
  "source_fixture_sha256":fixture_sha256,"source_fixture_status":"BUILT_NOT_ADMITTED",
  "source_dev":source_st.st_dev,"source_inode":source_st.st_ino,
  "source_mode":source_st.st_mode&0o777,"source_mtime_ns":source_st.st_mtime_ns,
  "files":rows,"file_count":len(rows),"source_bytes":total,
  "terminal_receipts":receipts,"selected_scope":selected_scope,
  "legacy_manifest_path":"artifact-hashes.tsv","legacy_manifest_sha256":sha(legacy_path),
  "prepared_utc_ns":time.time_ns(),"source_modified":False,"archive_created":False}
 # Shape/terminal matrix ID validation before persisting the exact proposed review payload.
 scope.validate_manifest_shape(manifest,ROOT)
 scope._verify_run_terminal(source,scenario_id)
 scope._verify_terminal_member(source,scenario_id,f"scenario/{scenario_id}/capture/report.json")
 scope._verify_terminal_member(source,scenario_id,f"scenario/{scenario_id}/runner-receipt.json")
 manifest_id=uuid.uuid4().hex;directory=INTENTS/run_id/manifest_id
 directory.mkdir(parents=True,mode=0o700)
 durable_json(directory/"manifest.json",manifest)
 return directory,manifest

def main():
 parser=argparse.ArgumentParser()
 parser.add_argument("--run-id",required=True)
 parser.add_argument("--host-action",required=True)
 parser.add_argument("--fixture-sha256",required=True)
 parser.add_argument("--selected-scope",default="none")
 args=parser.parse_args()
 sys.path.insert(0,str(ROOT/"python"))
 from actions import campaign_lock
 with campaign_lock(ROOT):
  directory,manifest=prepare(args.run_id,args.host_action,args.fixture_sha256,args.selected_scope)
  print(json.dumps({"status":"WARM_OUTPUT_INVENTORY_PREPARED_ROOT_REVIEW_REQUIRED",
   "manifest_path":str(directory/"manifest.json"),
   "root_review_path":str(directory/"root-review.json"),
   "scenario_id":manifest["scenario_id"],"file_count":manifest["file_count"],
   "source_bytes":manifest["source_bytes"],"source_modified":False,"archive_created":False},sort_keys=True))

if __name__=="__main__":main()
