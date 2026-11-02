#!/usr/bin/env python3
"""Trusted-system-Python verification of every pinned Python overlay member."""
from __future__ import annotations
import argparse,hashlib,json,os,stat
from pathlib import Path,PurePosixPath
EXPECTED_OVERLAY_MANIFEST_SHA256="44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04"
MAX_MANIFEST_BYTES=2*1024*1024
MAX_ENTRIES=10000
HASH_CHUNK=1024*1024

def sha_file(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as stream:
  for chunk in iter(lambda:stream.read(HASH_CHUNK),b""):h.update(chunk)
 return h.hexdigest()

def _safe_rel(raw):
 if not isinstance(raw,str) or not raw or "\\" in raw:raise ValueError("OVERLAY_PATH_INVALID")
 p=PurePosixPath(raw)
 if p.is_absolute() or p.as_posix()!=raw or any(part in ("",".","..") for part in p.parts):raise ValueError("OVERLAY_PATH_INVALID:"+raw)
 return p

def verify(root,output,expected_manifest_sha256=EXPECTED_OVERLAY_MANIFEST_SHA256):
 root=Path(root)
 if root.is_symlink() or not root.is_dir():raise ValueError("OVERLAY_ROOT_UNSAFE")
 root=root.resolve(strict=True)
 output=Path(output)
 if output.exists() or output.is_symlink():raise ValueError("OVERLAY_RECEIPT_MUST_BE_NEW")
 out_parent=output.parent.resolve(strict=True)
 if out_parent==root or root in out_parent.parents:raise ValueError("OVERLAY_RECEIPT_MUST_BE_OUTSIDE_OVERLAY")
 manifest=root/"overlay-files.sha256.json"
 if manifest.is_symlink() or not manifest.is_file():raise ValueError("OVERLAY_MANIFEST_UNSAFE")
 size=manifest.stat().st_size
 if not 0<size<=MAX_MANIFEST_BYTES:raise ValueError("OVERLAY_MANIFEST_SIZE")
 raw=manifest.read_bytes()
 if len(raw)!=size:raise ValueError("OVERLAY_MANIFEST_CHANGED")
 manifest_sha=hashlib.sha256(raw).hexdigest()
 if manifest_sha!=expected_manifest_sha256:raise ValueError("OVERLAY_MANIFEST_HASH")
 data=json.loads(raw);entries=data.get("entries")
 if not isinstance(entries,list) or len(entries)>MAX_ENTRIES:raise ValueError("OVERLAY_MANIFEST_ENTRIES")
 files={};declared_dirs=set();expected_dirs=set();seen_manifest_paths=set()
 for row in entries:
  if not isinstance(row,dict):raise ValueError("OVERLAY_ENTRY_TYPE")
  rel=row.get("path");safe=_safe_rel(rel)
  if rel=="overlay-files.sha256.json" or rel in seen_manifest_paths:raise ValueError("OVERLAY_ENTRY_DUPLICATE_OR_SELF:"+rel)
  seen_manifest_paths.add(rel)
  if row.get("type")=="directory":
   declared_dirs.add(rel)
  elif row.get("type")=="file":
   n=row.get("bytes");sha=row.get("sha256");mode=row.get("mode")
   if not isinstance(n,int) or n<0 or not isinstance(sha,str) or len(sha)!=64 or any(c not in "0123456789abcdef" for c in sha):
    raise ValueError("OVERLAY_FILE_ROW_INVALID:"+rel)
   try:mode_value=int(mode,8)
   except Exception as error:raise ValueError("OVERLAY_FILE_MODE_INVALID:"+rel) from error
   files[rel]={"bytes":n,"sha256":sha,"mode":mode_value}
  else:raise ValueError("OVERLAY_ENTRY_KIND:"+rel)
  parts=safe.parts
  expected_dirs.update(PurePosixPath(*parts[:i]).as_posix() for i in range(1,len(parts)))
 dirs=expected_dirs|declared_dirs
 if set(files)&dirs:raise ValueError("OVERLAY_FILE_DIRECTORY_COLLISION")
 seen_files=set();seen_dirs=set()
 for base,children,names in os.walk(root,followlinks=False):
  parent=Path(base)
  for name in children:
   path=parent/name
   if path.is_symlink():raise ValueError("OVERLAY_SYMLINK:"+str(path))
   seen_dirs.add(path.relative_to(root).as_posix())
  for name in names:
   path=parent/name
   if path.is_symlink() or not path.is_file():raise ValueError("OVERLAY_NONREGULAR_FILE:"+str(path))
   if path==manifest:continue
   rel=path.relative_to(root).as_posix()
   row=files.get(rel)
   if row is None:raise ValueError("OVERLAY_UNLISTED_FILE:"+rel)
   if path.stat().st_size!=row["bytes"]:raise ValueError("OVERLAY_SIZE_MISMATCH:"+rel)
   if stat.S_IMODE(path.stat().st_mode)!=row["mode"]:raise ValueError("OVERLAY_MODE_MISMATCH:"+rel)
   if sha_file(path)!=row["sha256"]:raise ValueError("OVERLAY_SHA256_MISMATCH:"+rel)
   seen_files.add(rel)
 if seen_files!=set(files):raise ValueError("OVERLAY_FILESET_MISMATCH")
 if seen_dirs!=dirs:raise ValueError("OVERLAY_DIRECTORY_SET_MISMATCH")
 result={"status":"OVERLAY_MEMBERS_VERIFIED","overlay_manifest_sha256":manifest_sha,
  "verified_files":len(seen_files),"verified_directories":len(seen_dirs),
  "verifier":"trusted_outer_guest_system_python","python_overlay_execution_started":False}
 output.parent.mkdir(parents=True,exist_ok=True)
 with output.open("x") as stream:
  json.dump(result,stream,sort_keys=True);stream.write("\n");stream.flush();os.fsync(stream.fileno())
 return result

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",required=True,type=Path)
 p.add_argument("--output",required=True,type=Path);p.add_argument("--expected-manifest-sha256",default=EXPECTED_OVERLAY_MANIFEST_SHA256)
 a=p.parse_args();print(json.dumps(verify(a.root,a.output,a.expected_manifest_sha256),sort_keys=True))
if __name__=="__main__":main()
