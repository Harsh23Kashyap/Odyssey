#!/usr/bin/env python3
"""Verify staged manifests, copy private guest inputs, and normalize copies for UID 65534."""
from __future__ import annotations
import argparse,hashlib,json,os,shutil,stat
from pathlib import Path,PurePosixPath
CHUNK=1024*1024
MAX_MANIFEST=2*1024*1024
EXECUTABLES={"probe/bootstrap","candidate/telemetry-extension/bootstrap","candidate/telemetry-limit-launcher"}
TOOLS={"verify_python_overlay.py":"9a8510e6a4139f54d70a56ee167a1bc72c1fcaa07fb4044bab2d6b753bda94d6",
 "verify_python_overlay_members.py":"6bdd3cdbfac0f30cd3c87a8ddd44a404d2d44521fae9ce1bc54551e336ed286c"}

def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as stream:
  for block in iter(lambda:stream.read(CHUNK),b""):h.update(block)
 return h.hexdigest()

def safe_rel(raw):
 if not isinstance(raw,str) or not raw or "\\" in raw:raise ValueError("COPY_PATH_INVALID")
 p=PurePosixPath(raw)
 if p.is_absolute() or p.as_posix()!=raw or any(x in ("",".","..") for x in p.parts):raise ValueError("COPY_PATH_INVALID:"+str(raw))
 return p

def regular_tree(root):
 root=Path(root)
 if root.is_symlink() or not root.is_dir():raise ValueError("COPY_ROOT_UNSAFE:"+str(root))
 for p in root.rglob("*"):
  if p.is_symlink():raise ValueError("COPY_TREE_SYMLINK:"+str(p))
  if not p.is_dir() and not p.is_file():raise ValueError("COPY_TREE_SPECIAL_FILE:"+str(p))

def verify_file_manifest(root,name):
 root=Path(root);regular_tree(root);manifest=root/name
 if manifest.is_symlink() or not manifest.is_file() or not 0<manifest.stat().st_size<=MAX_MANIFEST:raise ValueError("INPUT_MANIFEST_UNSAFE")
 data=json.loads(manifest.read_text());rows=data.get("files")
 if data.get("status")!="INPUT_BUNDLE_STAGED_NOT_RUN" or not isinstance(rows,list) or not 1<=len(rows)<=4096:
  raise ValueError("INPUT_MANIFEST_STATUS_OR_ROWS")
 expected={name};total=0
 for row in rows:
  rel=safe_rel(row.get("path")).as_posix()
  if rel in expected:raise ValueError("INPUT_MANIFEST_DUPLICATE:"+rel)
  p=root.joinpath(*PurePosixPath(rel).parts)
  if p.is_symlink() or not p.is_file() or p.stat().st_size!=row.get("bytes") or sha(p)!=row.get("sha256"):
   raise ValueError("INPUT_MEMBER_MISMATCH:"+rel)
  total+=p.stat().st_size;expected.add(rel)
 actual={p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
 if actual!=expected:raise ValueError("INPUT_FILESET_MISMATCH")
 return {"files":len(rows),"bytes":total,"manifest_sha256":sha(manifest)}

def verify_tools(root):
 root=Path(root);regular_tree(root);manifest=root/"tools-manifest.json"
 if manifest.is_symlink() or not manifest.is_file() or not 0<manifest.stat().st_size<=MAX_MANIFEST:raise ValueError("TOOLS_MANIFEST_UNSAFE")
 data=json.loads(manifest.read_text());rows=data.get("files")
 if data.get("status")!="OVERLAY_VERIFIERS_PINNED" or not isinstance(rows,list):raise ValueError("TOOLS_MANIFEST_STATUS")
 actual_rows={r.get("path"):r.get("sha256") for r in rows if isinstance(r,dict)}
 if actual_rows!=TOOLS:raise ValueError("TOOLS_MANIFEST_PIN_SET")
 expected={"tools-manifest.json"}
 for rel,expected_sha in actual_rows.items():
  safe_rel(rel);p=root/rel
  if p.is_symlink() or not p.is_file() or sha(p)!=expected_sha:raise ValueError("TOOLS_MEMBER_MISMATCH:"+rel)
  expected.add(rel)
 actual={p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
 if actual!=expected:raise ValueError("TOOLS_FILESET_MISMATCH")
 return {"files":len(rows),"manifest_sha256":sha(manifest)}

def normalize(root,uid,gid,mode_by_path=None,executables=None):
 root=Path(root);mode_by_path=mode_by_path or {};executables=executables or set()
 # Normalize child entries first, then root so that the root's private setup mode is intentionally opened.
 for p in root.rglob("*"):
  rel=p.relative_to(root).as_posix()
  os.chown(p,uid,gid,follow_symlinks=False)
  if p.is_dir():
   os.chmod(p,mode_by_path.get(rel,0o755))
  else:
   os.chmod(p,0o755 if rel in executables else mode_by_path.get(rel,0o644))
 os.chown(root,uid,gid)
 os.chmod(root,mode_by_path.get(".",0o755))

def copy_and_normalize(input_source,tools_source,overlay_source,state,results,tls,uid=65534,gid=65534):
 input_source=Path(input_source);tools_source=Path(tools_source);overlay_source=Path(overlay_source)
 state=Path(state);results=Path(results);tls=Path(tls)
 if state.is_symlink() or not state.is_dir() or state.stat().st_mode&0o077:raise ValueError("PRIVATE_STATE_DIRECTORY")
 inputs=verify_file_manifest(input_source,"input-manifest.json")
 tools=verify_tools(tools_source)
 regular_tree(overlay_source)
 overlay_manifest=overlay_source/"overlay-files.sha256.json"
 if overlay_manifest.is_symlink() or not overlay_manifest.is_file():raise ValueError("OVERLAY_SOURCE_MANIFEST")
 targets={"qualification":state/"qualification","tools":state/"tools","python-overlay":state/"python-overlay"}
 if any(p.exists() or p.is_symlink() for p in targets.values()):raise ValueError("PRIVATE_COPY_TARGET_EXISTS")
 shutil.copytree(input_source,targets["qualification"],symlinks=False)
 shutil.copytree(tools_source,targets["tools"],symlinks=False)
 shutil.copytree(overlay_source,targets["python-overlay"],symlinks=False)
 copied_inputs=verify_file_manifest(targets["qualification"],"input-manifest.json")
 copied_tools=verify_tools(targets["tools"])
 if copied_inputs["manifest_sha256"]!=inputs["manifest_sha256"] or copied_tools["manifest_sha256"]!=tools["manifest_sha256"]:
  raise ValueError("PRIVATE_COPY_MANIFEST_IDENTITY")
 # The trusted member verifier checks the overlay content and modes before and after this normalization.
 overlay_data=json.loads((targets["python-overlay"]/"overlay-files.sha256.json").read_text())
 overlay_modes={r["path"]:int(r["mode"],8) for r in overlay_data["entries"] if r.get("type") in ("file","directory")}
 normalize(targets["qualification"],uid,gid,executables=EXECUTABLES)
 normalize(targets["tools"],uid,gid)
 normalize(targets["python-overlay"],uid,gid,mode_by_path={**overlay_modes,".":0o755})
 if results.is_symlink() or not results.is_dir():raise ValueError("RESULTS_DIRECTORY")
 normalize(results,uid,gid)
 if tls.is_symlink() or not tls.is_dir():raise ValueError("TLS_DIRECTORY")
 key=tls/"server-key.pem";cert=tls/"server-cert.pem";setup=tls/"openssl-setup.json"
 if key.is_symlink() or cert.is_symlink() or setup.is_symlink() or not key.is_file() or not cert.is_file() or not setup.is_file():raise ValueError("TLS_ASSETS")
 os.chown(tls,uid,gid);os.chmod(tls,0o755);os.chown(key,uid,gid);os.chmod(key,0o600);os.chown(cert,uid,gid);os.chmod(cert,0o644);os.chown(setup,uid,gid);os.chmod(setup,0o644)
 result={"status":"PRIVATE_GUEST_COPIES_VERIFIED_AND_NORMALIZED","uid":uid,"gid":gid,
  "input_source":inputs,"input_copy":copied_inputs,"tools_source":tools,"tools_copy":copied_tools,
  "overlay_copy_bytes":sum(p.stat().st_size for p in targets["python-overlay"].rglob("*") if p.is_file()),
  "staged_source_modified":False,"overlay_source_modified":False,"copy_targets":{k:str(v) for k,v in targets.items()}}
 receipt=results/"guest-copy-normalization-receipt.json"
 with receipt.open("x") as stream:
  json.dump(result,stream,indent=2,sort_keys=True);stream.write("\n");stream.flush();os.fsync(stream.fileno())
 os.chown(receipt,uid,gid);os.chmod(receipt,0o644)
 return result

def main():
 p=argparse.ArgumentParser(description=__doc__)
 for arg in ("input-source","tools-source","overlay-source","state","results","tls"):p.add_argument("--"+arg,required=True,type=Path)
 p.add_argument("--uid",type=int,default=65534);p.add_argument("--gid",type=int,default=65534);a=p.parse_args()
 print(json.dumps(copy_and_normalize(a.input_source,a.tools_source,a.overlay_source,a.state,a.results,a.tls,a.uid,a.gid),sort_keys=True))
if __name__=="__main__":main()
