"""Path-aware native source closure and full Cargo vendor checksum inventory."""
import hashlib,json,os,stat
from pathlib import Path,PurePosixPath
ROOT_FILES=("Cargo.toml","Cargo.lock")
EXCLUDED_BUILD_OUTPUTS=("target","crates/granular-trace/target","crates/telemetry-fixed-heap/target","crates/telemetry-shared-ring/target")
INCLUDED_ROOTS=(".cargo/","config/","crates/","src/","vendor/")
RECOVERED=(
"vendor/registry-vendored/cc-1.4.5/src/target/apple.rs",
"vendor/registry-vendored/cc-1.4.5/src/target/generated.rs",
"vendor/registry-vendored/cc-1.4.5/src/target/llvm.rs",
"vendor/registry-vendored/cc-1.4.5/src/target/parser.rs")
class ClosureError(ValueError):pass
def canon(x):return (json.dumps(x,sort_keys=True,separators=(",",":"))+"\n").encode()
def full_source_pathset(root):
 root=Path(root);found=set(ROOT_FILES)
 if root.is_symlink() or not root.is_dir():raise ClosureError("SOURCE_ROOT_UNSAFE")
 for rel in INCLUDED_ROOTS:
  start=root/rel.rstrip("/")
  if start.is_symlink() or not start.is_dir():raise ClosureError("SOURCE_ROOT_MISSING")
  def fail(e):raise e
  for current,dirs,files in os.walk(start,topdown=True,followlinks=False,onerror=fail):
   base=Path(current)
   kept=[]
   for name in dirs:
    if (base/name).relative_to(root).as_posix() in EXCLUDED_BUILD_OUTPUTS:continue
    if (base/name).is_symlink():raise ClosureError("SOURCE_DIRECTORY_SYMLINK")
    kept.append(name)
   dirs[:]=kept
   for name in files:
    p=base/name
    if p.is_symlink() or not stat.S_ISREG(p.lstat().st_mode):raise ClosureError("SOURCE_FILE_UNSAFE")
    found.add(p.relative_to(root).as_posix())
 return found
def checksum_coverage(members,read_bytes):
 rows={r["path"]:r for r in members}
 if len(rows)!=len(members):raise ClosureError("DUPLICATE_MANIFEST_PATH")
 checksums=sorted(p for p in rows if p.startswith("vendor/registry-vendored/") and p.endswith("/.cargo-checksum.json"))
 packages=0;count=0;total=0;ledger=hashlib.sha256()
 for name in checksums:
  parts=PurePosixPath(name).parts
  if len(parts)!=4:raise ClosureError("CARGO_CHECKSUM_PACKAGE_LAYOUT")
  raw=read_bytes(name)
  if len(raw)>4*1024**2 or hashlib.sha256(raw).hexdigest()!=rows[name]["sha256"] or len(raw)!=rows[name]["bytes"]:raise ClosureError("CARGO_CHECKSUM_MANIFEST_IDENTITY")
  obj=json.loads(raw);files=obj.get("files")
  if not isinstance(files,dict):raise ClosureError("CARGO_CHECKSUM_FILES")
  packages+=1;package=name.rsplit("/",1)[0]
  for rel,want in sorted(files.items()):
   path=PurePosixPath(rel)
   if not isinstance(rel,str) or "\\" in rel or path.is_absolute() or any(x in ("",".","..") for x in rel.split("/")) or not path.parts:raise ClosureError("CARGO_CHECKSUM_UNSAFE_PATH")
   full=package+"/"+rel;row=rows.get(full)
   if row is None:raise ClosureError("CARGO_DECLARED_FILE_MISSING:"+full)
   if row["sha256"]!=want:raise ClosureError("CARGO_DECLARED_FILE_HASH:"+full)
   count+=1;total+=row["bytes"]
   ledger.update(canon({"path":full,"bytes":row["bytes"],"sha256":row["sha256"],"checksum_manifest_sha256":rows[name]["sha256"]}))
 return {"package_checksum_manifests":packages,"declared_files":count,"declared_file_bytes":total,"ordered_checksum_ledger_sha256":ledger.hexdigest()}
