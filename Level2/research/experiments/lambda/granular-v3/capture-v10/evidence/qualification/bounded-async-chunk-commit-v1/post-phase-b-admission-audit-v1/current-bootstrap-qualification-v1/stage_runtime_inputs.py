#!/usr/bin/env python3
"""Verify and stage the pinned current-native bootstrap fixture inputs.

This module performs no Docker, network, or cloud operations. All downloaded inputs
are rehashed before use. Archives are traversed manually; links and special files
are refused.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tarfile
import tempfile
import zipfile

OVERLAY_MANIFEST_REL = Path("evidence/qualification/bounded-async-chunk-commit-v1/phase-b-runtime-overlay-v1/overlay-files.original.json")
OVERLAY_MANIFEST_SHA = "44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04"
NATIVE_TAR_MEMBER = "hosted-native-result.tar.gz"
NATIVE_TAR_BYTES = 35725785
NATIVE_TAR_SHA = "207ad1cf7531dd4e10d760c1f1925b92500ca583f6ebf3a4dd9c261047b99a7c"
MAX_NATIVE_ZIP_EXPANDED = 256 * 1024 * 1024
MAX_OVERLAY_EXPANDED = 80 * 1024 * 1024
MAX_SMALL_ZIP_EXPANDED = 64 * 1024 * 1024
MAX_MEMBERS = 20000
OVERLAY_DERIVED_PARENTS = {"bin", "lib", "lib/python3.12"}
LICENSE_SHA = "f9bc4423732350eb0b3f7ed7e91d530298476f8fec0c6c427a1c04ade22655af"
LICENSE_BYTES = 6204
OVERLAY_FILE_COUNT = 599
OVERLAY_FILE_BYTES = 61195800

class StageError(ValueError):
    pass

def sha_stream(stream, sink=None, cap=None):
    h=hashlib.sha256(); n=0
    while True:
        b=stream.read(1024*1024)
        if not b: break
        n+=len(b)
        if cap is not None and n>cap: raise StageError("STREAM_SIZE_CAP")
        h.update(b)
        if sink is not None: sink.write(b)
    return h.hexdigest(), n

def file_identity(path):
    with path.open("rb") as f: d,n=sha_stream(f)
    return {"sha256":d,"bytes":n,"mode":stat.S_IMODE(path.stat().st_mode)}

def pin_file(path, row, *, mode=True):
    if path.is_symlink() or not path.is_file(): raise StageError("INPUT_NOT_REGULAR")
    ident=file_identity(path)
    if ident["sha256"]!=row.get("sha256") or ident["bytes"]!=row.get("bytes"):
        raise StageError("INPUT_IDENTITY_MISMATCH")
    if mode and "mode" in row:
        expected=int(row["mode"],0) if isinstance(row["mode"],str) else int(row["mode"])
        if ident["mode"]!=expected: raise StageError("INPUT_MODE_MISMATCH")
    return ident

def safe_name(name):
    if not isinstance(name,str) or not name or "\x00" in name or "\\" in name:
        raise StageError("UNSAFE_ARCHIVE_PATH")
    p=PurePosixPath(name)
    if p.is_absolute() or any(x in ("", ".", "..") for x in p.parts):
        raise StageError("UNSAFE_ARCHIVE_PATH")
    return p.as_posix()

def _write_stream(source, dest, expected, *, max_bytes=None, mode=None):
    dest.parent.mkdir(parents=True,exist_ok=True)
    flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL
    fd=os.open(dest,flags,0o600)
    try:
        with os.fdopen(fd,"wb") as out:
            d,n=sha_stream(source,out,max_bytes)
            out.flush(); os.fsync(out.fileno())
        if d!=expected["sha256"] or n!=expected["bytes"]:
            raise StageError("EXTRACTED_MEMBER_IDENTITY_MISMATCH")
        if mode is not None:
            os.chmod(dest,mode)
            if stat.S_IMODE(dest.stat().st_mode)!=mode: raise StageError("EXTRACTED_MODE_MISMATCH")
        return {"sha256":d,"bytes":n,"mode":mode if mode is not None else stat.S_IMODE(dest.stat().st_mode)}
    except Exception:
        try: dest.unlink()
        except OSError: pass
        raise

def _zip_regular(info):
    mode=(info.external_attr >> 16) & 0xffff
    kind=stat.S_IFMT(mode)
    return (not info.is_dir()) and kind in (0,stat.S_IFREG)

def _check_zip_names(zf, cap, *, max_members=MAX_MEMBERS):
    infos=zf.infolist()
    if len(infos)>max_members: raise StageError("ARCHIVE_MEMBER_COUNT_CAP")
    names=set(); total=0
    for i in infos:
        name=i.filename.rstrip("/") if i.is_dir() else i.filename
        safe_name(name)
        if name in names: raise StageError("ARCHIVE_DUPLICATE_PATH")
        names.add(name)
        if i.flag_bits & 1: raise StageError("ARCHIVE_ENCRYPTED_MEMBER")
        if not i.is_dir() and not _zip_regular(i): raise StageError("ARCHIVE_LINK_OR_SPECIAL_FILE")
        total+=i.file_size
        if total>cap: raise StageError("ARCHIVE_EXPANDED_SIZE_CAP")
    return infos,total

def _expected_input_objects(doc):
    rows=doc.get("input_objects")
    if not isinstance(rows,list) or len(rows)!=5: raise StageError("CANDIDATE_INPUT_SET_REFUSED")
    out={}
    for row in rows:
        name=row.get("filename")
        if name in out: raise StageError("CANDIDATE_INPUT_DUPLICATE")
        out[name]=row
    if set(out)!={"native-result.zip","native-package.zip","image.tar","overlay.tar.gz","sf1-lineitem.parquet"}:
        raise StageError("CANDIDATE_INPUT_NAMES_REFUSED")
    return out

def _verify_downloads(stage, doc):
    expected=_expected_input_objects(doc)
    proof_path=stage/"download-proof.json"
    if proof_path.is_symlink() or not proof_path.is_file(): raise StageError("DOWNLOAD_PROOF_MISSING")
    proof=json.loads(proof_path.read_text())
    rows=proof.get("objects")
    if not isinstance(rows,list) or len(rows)!=5: raise StageError("DOWNLOAD_PROOF_SET_REFUSED")
    seen=set(); results={}
    incoming=stage/"incoming"
    if incoming.is_symlink() or not incoming.is_dir(): raise StageError("INCOMING_NOT_DIRECTORY")
    for row in rows:
        name=row.get("filename")
        if name not in expected or name in seen: raise StageError("DOWNLOAD_PROOF_DUPLICATE_OR_UNKNOWN")
        want=expected[name]
        for k in ("filename","bytes","sha256","key"):
            if row.get(k)!=want.get(k): raise StageError("DOWNLOAD_PROOF_BINDING_REFUSED")
        if row.get("expected_etag")!=want.get("etag"): raise StageError("DOWNLOAD_PROOF_ETAG_REFUSED")
        p=incoming/name
        results[name]=pin_file(p,want,mode=False); seen.add(name)
    if seen!=set(expected): raise StageError("DOWNLOAD_PROOF_INCOMPLETE")
    members=list(incoming.iterdir())
    if len(members)!=5 or {p.name for p in members}!=set(expected) or any(p.is_symlink() or not p.is_file() for p in members):
        raise StageError("INCOMING_DIRECTORY_MEMBER_SET_REFUSED")
    return expected,results

def _zip_extract_member(zf, member, dest, expected, mode):
    infos=[i for i in zf.infolist() if i.filename==member]
    if len(infos)!=1 or not _zip_regular(infos[0]): raise StageError("EXPECTED_ZIP_MEMBER_MISSING_OR_UNSAFE")
    i=infos[0]
    if i.file_size!=expected["bytes"]: raise StageError("EXPECTED_ZIP_MEMBER_SIZE_REFUSED")
    with zf.open(i,"r") as src:
        return _write_stream(src,dest,expected,max_bytes=expected["bytes"],mode=mode)

def _stage_packages(stage, runtime, doc):
    incoming=stage/"incoming"
    pkg_row=next(x for x in doc["input_objects"] if x["filename"]=="native-package.zip")
    packages=runtime/"packages"; packages.mkdir(parents=True,exist_ok=False)
    binaries=runtime/"bundle"/"binaries"; binaries.mkdir(parents=True,exist_ok=False)
    package_rows=doc["packages"]
    with zipfile.ZipFile(incoming/"native-package.zip","r") as zf:
        infos,total=_check_zip_names(zf,MAX_SMALL_ZIP_EXPANDED)
        if {i.filename for i in infos}!={"environment.json","raw-provenance-receipt.json","worker.zip","telemetry-layer.zip"}:
            raise StageError("NATIVE_PACKAGE_MEMBER_SET_REFUSED")
        for filename,row in package_rows.items():
            if filename not in ("worker.zip","telemetry-layer.zip"): raise StageError("PACKAGE_NAME_REFUSED")
            with zf.open(filename) as src:
                _write_stream(src,packages/filename,row,max_bytes=row["bytes"],mode=0o644)
    roles={r["role"]:r for r in doc["native_roles"]}
    worker=packages/"worker.zip"
    with zipfile.ZipFile(worker,"r") as zf:
        bootstrap_bytes=int(roles["bootstrap"]["bytes"])
        infos,_=_check_zip_names(zf,bootstrap_bytes)
        if {i.filename for i in infos}!={"bootstrap"}: raise StageError("WORKER_ZIP_MEMBER_SET_REFUSED")
        r=roles["bootstrap"]
        _zip_extract_member(zf,"bootstrap",binaries/"bootstrap",r,int(r["mode"]))
    layer=packages/"telemetry-layer.zip"
    layer_members={"extensions/granular-telemetry":"telemetry-limit-launcher",
                   "granular-telemetry/telemetry-extension":"telemetry-extension",
                   "granular-telemetry/musl-COPYRIGHT.txt":"musl-COPYRIGHT.txt"}
    with zipfile.ZipFile(layer,"r") as zf:
        infos,_=_check_zip_names(zf,MAX_SMALL_ZIP_EXPANDED)
        if {i.filename for i in infos}!=set(layer_members): raise StageError("LAYER_ZIP_MEMBER_SET_REFUSED")
        for member,name in layer_members.items():
            if name=="musl-COPYRIGHT.txt":
                row={"sha256":LICENSE_SHA,"bytes":LICENSE_BYTES}
                _zip_extract_member(zf,member,binaries/name,row,0o644)
            else:
                role="telemetry-extension" if name=="telemetry-extension" else "telemetry-limit-launcher"
                r=roles[role]; _zip_extract_member(zf,member,binaries/name,r,int(r["mode"]))
    return packages,binaries

NATIVE_ROLE_FILENAMES={"bootstrap":"bootstrap","telemetry-extension":"telemetry-extension",
                      "telemetry-limit-launcher":"telemetry-limit-launcher"}

def native_bundle_path(bundle, role):
    if role not in NATIVE_ROLE_FILENAMES: raise StageError("NATIVE_BINARY_ROLE_REFUSED")
    return Path(bundle)/"binaries"/NATIVE_ROLE_FILENAMES[role]

def _stage_native_result(stage,runtime,doc):
    outer=stage/"incoming/native-result.zip"
    with zipfile.ZipFile(outer,"r") as zf:
        infos,total=_check_zip_names(zf,MAX_NATIVE_ZIP_EXPANDED)
        tar_infos=[i for i in infos if PurePosixPath(i.filename).name==NATIVE_TAR_MEMBER]
        if len(tar_infos)!=1 or not _zip_regular(tar_infos[0]): raise StageError("NATIVE_TAR_MEMBER_REFUSED")
        ti=tar_infos[0]
        if ti.file_size!=NATIVE_TAR_BYTES: raise StageError("NATIVE_TAR_SIZE_REFUSED")
        with zf.open(ti) as f: d,n=sha_stream(f,cap=NATIVE_TAR_BYTES)
        if (d,n)!=(NATIVE_TAR_SHA,NATIVE_TAR_BYTES): raise StageError("NATIVE_TAR_IDENTITY_REFUSED")
    roles={r["path"]:r for r in doc["native_roles"]}
    wanted=set(roles); found=set()
    with zipfile.ZipFile(outer,"r") as zf, zf.open(next(i for i in zf.infolist() if PurePosixPath(i.filename).name==NATIVE_TAR_MEMBER)) as nested:
        with tarfile.open(fileobj=nested,mode="r|gz") as tf:
            count=0; total=0
            for member in tf:
                count+=1
                if count>MAX_MEMBERS: raise StageError("NATIVE_TAR_MEMBER_COUNT_CAP")
                name=safe_name(member.name)
                if member.isdir():
                    continue
                if not member.isfile() or member.issym() or member.islnk(): raise StageError("NATIVE_TAR_LINK_OR_SPECIAL_FILE")
                if name not in wanted: continue
                if name in found: raise StageError("NATIVE_TAR_DUPLICATE_BINARY")
                row=roles[name]
                if member.size!=row["bytes"]: raise StageError("NATIVE_TAR_BINARY_SIZE_REFUSED")
                mode=member.mode & 0o777
                if mode!=int(row["mode"]): raise StageError("NATIVE_TAR_BINARY_MODE_REFUSED")
                src=tf.extractfile(member)
                if src is None: raise StageError("NATIVE_TAR_MEMBER_UNREADABLE")
                # Stream into a temporary file under runtime for bounded-memory verification.
                tmp=runtime/(".native-"+str(len(found))+".tmp")
                _write_stream(src,tmp,row,max_bytes=row["bytes"],mode=mode)
                # Compare independently extracted build ELF bytes with the packaged ELF.
                role=row["role"]
                try: dest=native_bundle_path(runtime/"bundle",role)
                except StageError:
                    tmp.unlink()
                    raise
                if file_identity(tmp)["sha256"]!=file_identity(dest)["sha256"]:
                    tmp.unlink(); raise StageError("NATIVE_AND_PACKAGE_BINARY_DIVERGE")
                tmp.unlink(); found.add(name)
            if found!=wanted: raise StageError("NATIVE_TAR_BINARY_SET_INCOMPLETE")
    return {roles[p]["role"]:roles[p] for p in sorted(wanted)}

def _manifest_file_rows(manifest):
    rows=manifest.get("files")
    if not isinstance(rows,list) or not rows: raise StageError("SOURCE_BUNDLE_MANIFEST_INVALID")
    return rows

def _copy_source_bundle(stage, runtime, doc):
    src=stage/"source-bundle"
    manifest_path=src/"selected-files.sha256.json"
    if manifest_path.is_symlink() or not manifest_path.is_file(): raise StageError("SOURCE_BUNDLE_MANIFEST_MISSING")
    raw=manifest_path.read_bytes()
    bundle_pin=doc["source_freeze"]
    if hashlib.sha256(raw).hexdigest()!=bundle_pin["source_bundle_expected_sha256"]:
        raise StageError("SOURCE_BUNDLE_MANIFEST_SHA_REFUSED")
    original=json.loads(raw); rows=_manifest_file_rows(original)
    if len(rows)!=bundle_pin["source_bundle_file_count"]: raise StageError("SOURCE_BUNDLE_COUNT_REFUSED")
    declared=set(); total=0
    for row in rows:
        rel=safe_name(row.get("path",""))
        if rel in declared: raise StageError("SOURCE_BUNDLE_DUPLICATE_PATH")
        declared.add(rel)
        p=src.joinpath(*PurePosixPath(rel).parts)
        pin_file(p,row,mode=False); total+=row["bytes"]
    if total!=bundle_pin["source_bundle_bytes"]: raise StageError("SOURCE_BUNDLE_TOTAL_REFUSED")
    actual=set()
    for q in src.rglob("*"):
        if q.is_symlink(): raise StageError("SOURCE_BUNDLE_SYMLINK_REFUSED")
        if q.is_file(): actual.add(q.relative_to(src).as_posix())
        elif not q.is_dir(): raise StageError("SOURCE_BUNDLE_SPECIAL_FILE_REFUSED")
    if actual != declared | {"selected-files.sha256.json"}: raise StageError("SOURCE_BUNDLE_MEMBER_SET_REFUSED")
    dest=runtime/"bundle"
    shutil.copytree(src,dest,symlinks=False)
    # Verify copy before adding binaries. The original source bundle remains untouched.
    for row in rows: pin_file(dest.joinpath(*PurePosixPath(row["path"]).parts),row,mode=False)
    return original,rows,dest

def _load_overlay_manifest(source):
    path=source/OVERLAY_MANIFEST_REL
    if path.is_symlink() or not path.is_file(): raise StageError("OVERLAY_MANIFEST_MISSING")
    raw=path.read_bytes()
    digest=hashlib.sha256(raw).hexdigest()
    if digest!=OVERLAY_MANIFEST_SHA: raise StageError("OVERLAY_MANIFEST_SHA_REFUSED")
    doc=json.loads(raw)
    if doc.get("regular_file_count")!=599 or doc.get("declared_and_written_file_bytes")!=61195800:
        raise StageError("OVERLAY_MANIFEST_SUMMARY_REFUSED")
    if doc.get("entry_count")!=636 or not isinstance(doc.get("entries"),list):
        raise StageError("OVERLAY_MANIFEST_SCHEMA_REFUSED")
    return path,raw,doc

def extract_overlay_tar(archive, destination, manifest_path, manifest_raw=None):
    manifest_path=Path(manifest_path)
    raw=manifest_path.read_bytes() if manifest_raw is None else manifest_raw
    if hashlib.sha256(raw).hexdigest()!=OVERLAY_MANIFEST_SHA: raise StageError("OVERLAY_MANIFEST_SHA_REFUSED")
    pinned=json.loads(raw); rows=pinned["entries"]
    expected={}; dirs=set(); dir_modes={}
    for row in rows:
        name=safe_name(row.get("path",""))
        if name in expected or name in dirs: raise StageError("OVERLAY_MANIFEST_DUPLICATE_PATH")
        typ=row.get("type")
        if typ=="file":
            expected[name]=row
        elif typ=="directory":
            dirs.add(name); dir_modes[name]=int(row["mode"],0) if isinstance(row["mode"],str) else int(row["mode"])
        else: raise StageError("OVERLAY_MANIFEST_TYPE_REFUSED")
    if len(expected)!=OVERLAY_FILE_COUNT: raise StageError("OVERLAY_MANIFEST_FILE_COUNT_REFUSED")
    dest=Path(destination)
    if dest.exists(): raise StageError("OVERLAY_DESTINATION_EXISTS")
    dest.mkdir(parents=True)
    seen=set(); seen_dirs=set(); total=0; count=0
    if dirs & OVERLAY_DERIVED_PARENTS:
        derived_extra=OVERLAY_DERIVED_PARENTS-dirs
    else:
        derived_extra=OVERLAY_DERIVED_PARENTS
    if len(derived_extra)!=3: raise StageError("OVERLAY_DERIVED_PARENT_SET_REFUSED")
    allowed_dirs=dirs | OVERLAY_DERIVED_PARENTS
    with tarfile.open(archive,"r:gz") as tf:
        for m in tf:
            count+=1
            if count>MAX_MEMBERS: raise StageError("OVERLAY_MEMBER_COUNT_CAP")
            name=safe_name(m.name)
            if name=="overlay-files.sha256.json":
                if count!=1 or not m.isfile() or m.size!=len(raw): raise StageError("OVERLAY_ARCHIVE_MANIFEST_MEMBER_REFUSED")
                f=tf.extractfile(m); body=f.read(len(raw)+1) if f else b""
                if body!=raw: raise StageError("OVERLAY_ARCHIVE_MANIFEST_CONTENT_REFUSED")
                continue
            if m.isdir():
                if name not in allowed_dirs: raise StageError("OVERLAY_UNLISTED_DIRECTORY")
                if name in seen_dirs: raise StageError("OVERLAY_DUPLICATE_DIRECTORY")
                if name in OVERLAY_DERIVED_PARENTS and name not in dirs and (m.mode & 0o777)!=0o755:
                    raise StageError("OVERLAY_DERIVED_DIRECTORY_MODE_REFUSED")
                if name in dir_modes and (m.mode & 0o777)!=dir_modes[name]: raise StageError("OVERLAY_DIRECTORY_MODE_REFUSED")
                seen_dirs.add(name); (dest/name).mkdir(parents=True,exist_ok=True); os.chmod(dest/name,m.mode & 0o777)
                continue
            if not m.isfile() or m.issym() or m.islnk(): raise StageError("OVERLAY_LINK_OR_SPECIAL_FILE")
            if name not in expected or name in seen: raise StageError("OVERLAY_UNLISTED_OR_DUPLICATE_FILE")
            row=expected[name]
            if m.size!=row["bytes"]: raise StageError("OVERLAY_MEMBER_SIZE_REFUSED")
            mode=m.mode&0o777; wantmode=int(row["mode"],0) if isinstance(row["mode"],str) else int(row["mode"])
            if mode!=wantmode: raise StageError("OVERLAY_MEMBER_MODE_REFUSED")
            f=tf.extractfile(m)
            if f is None: raise StageError("OVERLAY_MEMBER_UNREADABLE")
            _write_stream(f,dest/name,row,max_bytes=row["bytes"],mode=wantmode)
            seen.add(name); total+=row["bytes"]
            if total>MAX_OVERLAY_EXPANDED: raise StageError("OVERLAY_EXPANDED_SIZE_CAP")
        if seen!=set(expected): raise StageError("OVERLAY_FILE_SET_INCOMPLETE")
        if seen_dirs!=allowed_dirs: raise StageError("OVERLAY_DIRECTORY_SET_INCOMPLETE")
        if total!=OVERLAY_FILE_BYTES: raise StageError("OVERLAY_TOTAL_BYTES_REFUSED")
    manifest_out=dest/"overlay-files.sha256.json"
    with manifest_out.open("xb") as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    os.chmod(manifest_out,0o644)
    if manifest_out.read_bytes()!=raw or stat.S_IMODE(manifest_out.stat().st_mode)!=0o644:
        raise StageError("OVERLAY_MANIFEST_OUTPUT_REFUSED")
    # Every path remains under destination and all file content/modes were checked.
    return {"path":str(dest),"files":len(seen),"bytes":total,"manifest_sha256":OVERLAY_MANIFEST_SHA}

def _stage_overlay(stage,runtime,source,doc):
    row=next(x for x in doc["input_objects"] if x["filename"]=="overlay.tar.gz")
    manifest_path,raw,manifest=_load_overlay_manifest(source)
    if manifest_path.stat().st_size<=0: raise StageError("OVERLAY_MANIFEST_EMPTY")
    out=runtime/"overlay"
    receipt=extract_overlay_tar(stage/"incoming/overlay.tar.gz",out,manifest_path,raw)
    want=next(x for x in doc["input_objects"] if x["filename"]=="overlay.tar.gz")
    if want["overlay_manifest_sha256"]!=OVERLAY_MANIFEST_SHA: raise StageError("OVERLAY_CANDIDATE_BINDING_REFUSED")
    return receipt

def _copy_input(stage,runtime,doc):
    row=next(x for x in doc["input_objects"] if x["filename"]=="sf1-lineitem.parquet")
    dest=runtime/"fixture-input"/"lineitem.parquet"
    with (stage/"incoming"/row["filename"]).open("rb") as src:
        _write_stream(src,dest,row,max_bytes=row["bytes"],mode=0o644)
    return {"path":str(dest),"sha256":row["sha256"],"bytes":row["bytes"],"mode":0o644}

def _write_runtime_manifest(bundle, original, original_rows, binaries, roles):
    rows=list(original_rows)
    added=[]
    for name in ("bootstrap","telemetry-extension","telemetry-limit-launcher","musl-COPYRIGHT.txt"):
        p=binaries/name; ident=file_identity(p)
        row={"path":"binaries/"+name,"sha256":ident["sha256"],"bytes":ident["bytes"],"mode":ident["mode"]}
        rows.append(row); added.append(row)
    updated=dict(original); updated["files"]=rows
    if "file_count" in updated: updated["file_count"]=len(rows)
    if "total_bytes" in updated: updated["total_bytes"]=sum(r["bytes"] for r in rows)
    raw=(json.dumps(updated,indent=2,sort_keys=True)+"\n").encode()
    path=bundle/"selected-files.sha256.json"
    temp=bundle/"selected-files.sha256.json.tmp"
    with temp.open("xb") as f: f.write(raw); f.flush(); os.fsync(f.fileno())
    os.replace(temp,path)
    return {"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"file_count":len(rows),
            "added_binary_rows":added}

def stage(stage:Path, source:Path, doc:dict)->dict:
    """Stage validated inputs beneath stage/runtime; never invokes Docker or network."""
    stage=Path(stage).resolve(strict=True); source=Path(source).resolve(strict=True)
    if doc.get("schema")!="current-native-bootstrap-inputs-v1": raise StageError("CANDIDATE_SCHEMA_REFUSED")
    expected,downloaded=_verify_downloads(stage,doc)
    runtime=stage/"runtime"
    if runtime.exists(): raise StageError("RUNTIME_DESTINATION_EXISTS")
    runtime.mkdir(mode=0o700)
    original,source_rows,bundle=_copy_source_bundle(stage,runtime,doc)
    packages,binaries=_stage_packages(stage,runtime,doc)
    native_roles=_stage_native_result(stage,runtime,doc)
    overlay=_stage_overlay(stage,runtime,source,doc)
    inp=_copy_input(stage,runtime,doc)
    bundle_manifest=_write_runtime_manifest(bundle,original,source_rows,binaries,native_roles)
    image=stage/"incoming/image.tar"
    pin_file(image,expected["image.tar"],mode=False)
    receipt={"schema":"current-native-runtime-inputs-v1","status":"STAGED_VERIFIED_NOT_EXECUTED",
      "campaign_admission":False,"lambda_invoked":False,"docker_invoked":False,
      "paths":{"runtime":str(runtime),"bundle":str(bundle),"overlay":str(runtime/"overlay"),
        "binaries":str(binaries),"packages":str(packages),"input":inp["path"],
        "image_readonly":str(image),"source_bundle_original":str(stage/"source-bundle"),
        "incoming_readonly":str(stage/"incoming")},
      "downloaded_inputs":{k:{"sha256":expected[k]["sha256"],"bytes":expected[k]["bytes"],"key":expected[k]["key"],
        "etag":expected[k]["etag"],"path":str(stage/"incoming"/k)} for k in sorted(expected)},
      "native_tar_member":{"member":NATIVE_TAR_MEMBER,"sha256":NATIVE_TAR_SHA,"bytes":NATIVE_TAR_BYTES},
      "binaries":{p.name:file_identity(p) for p in sorted(binaries.iterdir())},
      "packages":{p.name:file_identity(p) for p in sorted(packages.iterdir())},
      "overlay":overlay,"input":inp,"bundle_manifest":bundle_manifest}
    receipt_path=runtime/"stage-receipt.json"
    receipt.update({"bundle":str(bundle),"overlay":str(runtime/"overlay"),"binaries":str(binaries),
      "packages":str(packages),"input":inp["path"],"image":str(image),"receipt":str(receipt_path)})
    data=(json.dumps(receipt,indent=2,sort_keys=True)+"\n").encode()
    with receipt_path.open("xb") as f: f.write(data); f.flush(); os.fsync(f.fileno())
    return receipt

def main():
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument("--stage-root",type=Path,required=True)
    ap.add_argument("--source-root",type=Path,required=True)
    ap.add_argument("--candidate",type=Path,default=Path(__file__).with_name("candidate-inputs-v1.json"))
    a=ap.parse_args()
    doc=json.loads(a.candidate.read_text())
    result=stage(a.stage_root,a.source_root,doc)
    print(json.dumps({"status":result["status"],"runtime":result["paths"]["runtime"],
                      "receipt":result["paths"]["runtime"]+"/stage-receipt.json"},sort_keys=True))
if __name__=="__main__": main()
