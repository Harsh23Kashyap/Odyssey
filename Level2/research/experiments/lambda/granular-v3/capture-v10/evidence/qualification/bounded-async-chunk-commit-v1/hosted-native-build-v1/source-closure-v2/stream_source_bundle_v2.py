#!/usr/bin/env python3
"""Local-only corrected source closure. No AWS or deployment entrypoints."""
import argparse,hashlib,importlib.util,io,json,os,stat,subprocess,tarfile
from pathlib import Path
HERE=Path(__file__).resolve().parent;BASE=HERE.parent
WORKFLOW=BASE/"workflow-v1"
OLD_MANIFEST=WORKFLOW/"source-candidate-manifest.json"
OLD_SHA="076218b532785bf4dcb033db095e51e384f7acade094dc39db5e774977f8a600"
AUDIT=BASE.parent/"vendor-registry-checksum-audit-v2/summary.json"
AUDIT_SHA="7ec124be2f8db5a8e04ae08a23e02a6b7531b60bfbfc9d16f3c484cc667f05a4"
OLD_UPLOADER=BASE/"stream_source_bundle.py"
OLD_UPLOADER_SHA="ff5903395f179cf91f074ba5eb57333cdc3662544a52f8252c59a3e9d2e8d73a"
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
policy=load("source_closure_policy_v2",WORKFLOW/"source_closure_v2_policy.py")
canon=policy.canon
def digest(path):
 h=hashlib.sha256();n=0
 with Path(path).open("rb") as f:
  for b in iter(lambda:f.read(1024**2),b""):h.update(b);n+=len(b)
 return h.hexdigest(),n
def safe_file(root,rel):
 p=Path(root)
 for part in Path(rel).parts:
  p=p/part
  if p.is_symlink():raise ValueError("SOURCE_SYMLINK")
 if not stat.S_ISREG(p.lstat().st_mode):raise ValueError("SOURCE_NOT_REGULAR")
 return p
def state(root,paths):
 rows=[]
 for name in sorted(paths):
  p=safe_file(root,name);a=p.stat();h,n=digest(p);b=p.stat()
  identity=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,stat.S_IMODE(s.st_mode))
  if identity(a)!=identity(b) or n!=b.st_size:raise ValueError("SOURCE_CHANGED_DURING_HASH")
  rows.append({"path":name,"sha256":h,"bytes":n,"mode":stat.S_IMODE(b.st_mode),"dev":b.st_dev,"inode":b.st_ino,"mtime_ns":b.st_mtime_ns})
 return rows
def build_manifest(root,old_path=OLD_MANIFEST,audit_path=AUDIT):
 root=Path(root).resolve(strict=True);root_st=root.stat()
 raw=old_path.read_bytes();audit_raw=audit_path.read_bytes()
 if hashlib.sha256(raw).hexdigest()!=OLD_SHA or hashlib.sha256(audit_raw).hexdigest()!=AUDIT_SHA:raise ValueError("HISTORICAL_INPUT_PIN")
 old=json.loads(raw);audit=json.loads(audit_raw)
 if audit["status"]!="COMPLETE" or any(audit[k] for k in ("invalid_count","mismatch_count","missing_declared_count")):raise ValueError("VENDOR_AUDIT_NOT_COMPLETE")
 if audit["package_checksum_manifests_scanned"]!=440 or audit["regular_declared_files_sha256_checked"]!=21302:raise ValueError("VENDOR_AUDIT_COUNTS")
 ledger=audit_path.parent/audit["full_ledger"]
 if digest(ledger)!=(audit["ledger_sha256"],audit["ledger_bytes"]):raise ValueError("VENDOR_AUDIT_LEDGER_PIN")
 delta={r["path"]:r for r in audit["declared_present_but_excluded_from_freeze"]}
 if set(delta)!=set(policy.RECOVERED) or audit["declared_present_but_excluded_count"]!=4:raise ValueError("RECOVERY_DELTA_NOT_EXACT_FOUR")
 expected={r["path"] for r in old["members"]}|set(delta)
 paths=policy.full_source_pathset(root)
 if paths!=expected:raise ValueError("FULL_MANAGED_SOURCE_PATHSET_DRIFT")
 head_before=subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip()
 before=state(root,paths);actual={r["path"]:r for r in before};members=[]
 for row in old["members"]:
  now=actual[row["path"]]
  if any(now[k]!=row[k] for k in ("sha256","bytes","mode")):raise ValueError("HISTORICAL_MEMBER_DRIFT:"+row["path"])
  members.append(dict(row))
 for name,row in sorted(delta.items()):
  now=actual[name]
  if (now["sha256"],now["bytes"])!=(row["declared_sha256"],row["bytes"]):raise ValueError("RECOVERED_VENDOR_IDENTITY")
  members.append({k:now[k] for k in ("path","sha256","bytes","mode")}|{"source_kind":"cargo_checksum_verified_vendor_recovery"})
 members.sort(key=lambda r:r["path"])
 coverage=policy.checksum_coverage(members,lambda name:safe_file(root,name).read_bytes())
 if (coverage["package_checksum_manifests"],coverage["declared_files"],coverage["declared_file_bytes"])!=(440,21302,audit["checked_file_bytes"]):raise ValueError("FULL_CARGO_COVERAGE_MISMATCH")
 after_paths=policy.full_source_pathset(root);after=state(root,after_paths)
 head_after=subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip()
 if paths!=after_paths or before!=after or head_before!=head_after:raise ValueError("SOURCE_CHANGED_DURING_GENERATION")
 result={k:v for k,v in old.items() if k not in ("schema","members","path_count","path_bytes","excluded_classes")}
 result.update({"schema":"hosted-native-build-source-candidate-v2","members":members,"path_count":len(members),"path_bytes":sum(r["bytes"] for r in members),"excluded_build_outputs":list(policy.EXCLUDED_BUILD_OUTPUTS),"excluded_classes":["Explicit known project and managed-crate Cargo output paths only","roots outside declared source scope","symlinks and nonregular entries rejected"],"historical_baseline":{"manifest_sha256":OLD_SHA,"member_count":old["path_count"],"path_bytes":old["path_bytes"],"source_freeze_sha256":old["base_freeze_sha256"],"complete_build_closure":False,"defect":"Generic target path-segment exclusion omitted four checksum-declared cc vendor source files"},"recovered_vendor_sources":[r for r in members if r["path"] in delta],"vendor_checksum_coverage":coverage,"vendor_checksum_audit":{"summary_sha256":AUDIT_SHA,"ledger_sha256":audit["ledger_sha256"],"ledger_bytes":audit["ledger_bytes"]},"path_policy":"All regular files in managed roots, including all nested vendor target names; no generic path-segment exclusions"})
 if (result["path_count"],result["path_bytes"])!=(24408,438547105):raise ValueError("CORRECTED_CLOSURE_TOTALS")
 proof={"schema":"source-closure-v2-generation-proof-v1","status":"FULL_SOURCE_BEFORE_AFTER_IDENTICAL","root":{"path":str(root),"dev":root_st.st_dev,"inode":root_st.st_ino},"head_before":head_before,"head_after":head_after,"before_state_sha256":hashlib.sha256(canon(before)).hexdigest(),"after_state_sha256":hashlib.sha256(canon(after)).hexdigest(),"path_count":len(paths),"historical_member_identities_unchanged":True,"recovered_count":4,"recovered_bytes":57286,"campaign_admission":False}
 return result,proof
def write_tar(root,manifest,sink):
 if digest(OLD_UPLOADER)[0]!=OLD_UPLOADER_SHA:raise ValueError("PINNED_TAR_WRITER_CHANGED")
 return load("historical_tar_writer",OLD_UPLOADER).write_tar(Path(root),manifest,sink)
def verify_archive_stream(stream,manifest):
 """Verify a readable gzip file object without extracting files or seeking."""
 expected=manifest["members"];actual=[];saved={}
 with tarfile.open(fileobj=stream,mode="r|gz") as tar:
  first=tar.next()
  if first is None or first.name!="source-manifest.json" or not first.isreg() or first.size>8*1024**2:raise ValueError("EMBEDDED_MANIFEST_HEADER")
  raw=tar.extractfile(first).read(first.size+1)
  if raw!=canon(manifest):raise ValueError("EMBEDDED_MANIFEST_IDENTITY")
  for row in expected:
   member=tar.next()
   if member is None or member.name!="tree/"+row["path"] or not member.isreg() or member.size!=row["bytes"] or stat.S_IMODE(member.mode)!=row["mode"]:raise ValueError("ARCHIVE_MEMBER_IDENTITY")
   h=hashlib.sha256();n=0;body=tar.extractfile(member);keep=row["path"].endswith("/.cargo-checksum.json");small=bytearray()
   if keep and member.size>4*1024**2:raise ValueError("ARCHIVED_CHECKSUM_SIZE")
   for block in iter(lambda:body.read(1024**2),b""):
    h.update(block);n+=len(block)
    if keep:small.extend(block)
   if (h.hexdigest(),n)!=(row["sha256"],row["bytes"]):raise ValueError("ARCHIVE_MEMBER_HASH")
   actual.append(dict(row))
   if keep:saved[row["path"]]=bytes(small)
  if tar.next() is not None:raise ValueError("ARCHIVE_EXTRA_MEMBER")
  tail=tar.fileobj.read(10241)
  if len(tail)>10240 or any(tail):raise ValueError("ARCHIVE_PADDING")
 coverage=policy.checksum_coverage(actual,lambda name:saved[name])
 if coverage!=manifest["vendor_checksum_coverage"]:raise ValueError("ARCHIVED_CARGO_CHECKSUM_COVERAGE")
 return {"status":"ALL_ARCHIVE_MEMBERS_AND_CARGO_CHECKSUM_MAPS_VERIFIED","member_count":len(actual),"path_bytes":sum(r["bytes"] for r in actual),"vendor_checksum_coverage":coverage,"campaign_admission":False,"lambda_invoked":False}
def verify_archive_bytes(data,manifest):
 """Verify bounded caller-owned compressed bytes, including all archived Cargo maps."""
 if len(data)>128*1024**2:raise ValueError("COMPRESSED_ARCHIVE_BYTES_LIMIT")
 result=verify_archive_stream(io.BytesIO(data),manifest)
 result["archive_sha256"]=hashlib.sha256(data).hexdigest();result["archive_bytes"]=len(data)
 return result
def verify_archive(archive,manifest):
 with Path(archive).open("rb") as stream:result=verify_archive_stream(stream,manifest)
 result["archive_sha256"],result["archive_bytes"]=digest(archive)
 return result
def main():
 p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group(required=True);g.add_argument("--prepare",action="store_true");g.add_argument("--verify-archive",type=Path);p.add_argument("--root",type=Path,default=Path.cwd());p.add_argument("--manifest",type=Path,default=HERE/"candidate-manifest-v2.json");a=p.parse_args()
 if a.prepare:
  manifest,proof=build_manifest(a.root)
  if a.manifest.exists():raise ValueError("MANIFEST_OUTPUT_EXISTS")
  a.manifest.write_bytes(canon(manifest));(a.manifest.parent/"generation-proof-v2.json").write_bytes(canon(proof));print(hashlib.sha256(canon(manifest)).hexdigest(),manifest["path_count"],manifest["path_bytes"])
 else:print(json.dumps(verify_archive(a.verify_archive,json.loads(a.manifest.read_bytes())),sort_keys=True))
if __name__=="__main__":main()
