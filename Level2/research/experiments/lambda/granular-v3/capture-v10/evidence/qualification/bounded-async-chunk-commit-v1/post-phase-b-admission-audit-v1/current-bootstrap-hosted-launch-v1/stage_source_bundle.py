"""Stage current frozen controller/config bytes for local native qualification."""
import argparse,hashlib,json,shutil
from pathlib import Path,PurePosixPath
FREEZE_SHA="7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d"
BUILD_SHA="4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17"
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def regular(root,rel):
 q=PurePosixPath(rel)
 if q.is_absolute() or ".." in q.parts:raise ValueError("UNSAFE_SOURCE_PATH")
 p=root
 for s in q.parts:
  p=p/s
  if p.is_symlink():raise ValueError("SOURCE_SYMLINK")
 if not p.is_file():raise ValueError("SOURCE_NOT_REGULAR:"+rel)
 return p
def build(root,output):
 root=Path(root).resolve();output=Path(output)
 if output.exists() or output.is_symlink():raise ValueError("EXISTING_SOURCE_BUNDLE")
 freeze=regular(root,"evidence/source/freeze.json");manifest=regular(root,"evidence/build/manifest.json")
 if sha(freeze)!=FREEZE_SHA or sha(manifest)!=BUILD_SHA:raise ValueError("CURRENT_BUILD_FREEZE_MISMATCH")
 f=json.loads(freeze.read_text());b=json.loads(manifest.read_text())
 if b["source_freeze_sha256"]!=FREEZE_SHA:raise ValueError("BUILD_FREEZE_BINDING")
 selected=[r for r in f["artifacts"] if r["path"].startswith(("python/","config/"))]
 if not selected or len(selected)>2000 or sum(r["bytes"] for r in selected)>64*1024**2:raise ValueError("SOURCE_BUNDLE_SCOPE")
 files=[]
 # Rehash every selected byte before creating output.
 for row in selected:
  src=regular(root,row["path"])
  if src.stat().st_size!=row["bytes"] or sha(src)!=row["sha256"]:raise ValueError("FROZEN_SOURCE_CHANGED:"+row["path"])
  files.append(("source/"+row["path"],src,row["bytes"],row["sha256"]))
 for name,src in [("canonical-build-manifest.json",manifest),("source-freeze.json",freeze)]:
  files.append(("build-identities/"+name,src,src.stat().st_size,sha(src)))
 output.mkdir(parents=True,mode=0o755)
 rows=[]
 for name,src,size,digest in sorted(files):
  dest=output/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,dest);dest.chmod(0o644)
  if dest.stat().st_size!=size or sha(dest)!=digest:raise ValueError("SOURCE_COPY_MISMATCH")
  rows.append({"path":name,"bytes":size,"sha256":digest})
 result={"schema_version":1,"source_freeze_sha256":FREEZE_SHA,"build_manifest_sha256":BUILD_SHA,
  "scope":"FROZEN_CONTROLLER_AND_CONFIG_ONLY_BINARIES_STAGED_SEPARATELY","files":rows}
 target=output/"selected-files.sha256.json";target.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
 return {"manifest_sha256":sha(target),"files":len(rows),"bytes":sum(r["bytes"] for r in rows)}
if __name__=="__main__":
 p=argparse.ArgumentParser();p.add_argument("--source-root",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
 print(json.dumps(build(a.source_root,a.output),sort_keys=True))
