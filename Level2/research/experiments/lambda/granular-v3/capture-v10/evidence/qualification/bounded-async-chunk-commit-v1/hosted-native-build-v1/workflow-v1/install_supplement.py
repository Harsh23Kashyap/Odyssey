#!/usr/bin/env python3
"""Install three already-verified test-supplement members without overwriting the extracted source."""
import argparse, hashlib, json, os, stat
from pathlib import Path, PurePosixPath

FIXED=("tests/execute_result_allocator_ownership.rs","tests/rust_instrumentation_fixture.rs","python/trace_reader.py")
def sha(path):
    h=hashlib.sha256(); n=0
    with Path(path).open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b); n+=len(b)
    return h.hexdigest(),n
def install(root,extracted,manifest_path,expected_sha,receipt):
    raw=Path(manifest_path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected_sha: raise RuntimeError("SUPPLEMENT_MANIFEST_SHA")
    manifest=json.loads(raw); rows=manifest.get("members",[])
    if manifest.get("schema")!="hosted-native-test-source-supplement-v1" or manifest.get("status")!="ROOT_APPROVED_HOSTED_NATIVE_TEST_SOURCE" or tuple(x.get("path") for x in rows)!=FIXED:
        raise RuntimeError("SUPPLEMENT_MANIFEST_SCOPE")
    root=Path(root); extracted=Path(extracted)
    if root.is_symlink() or not root.is_dir(): raise RuntimeError("SOURCE_ROOT")
    installed=[]
    for row in rows:
        rel=PurePosixPath(row["path"])
        if rel.is_absolute() or any(x in ("",".","..") for x in rel.parts): raise RuntimeError("SUPPLEMENT_PATH")
        src=extracted.joinpath(*rel.parts); st=src.lstat()
        if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode): raise RuntimeError("SUPPLEMENT_SOURCE_TYPE")
        source_sha,source_bytes=sha(src)
        if (source_sha,source_bytes)!=(row["sha256"],row["bytes"]): raise RuntimeError("SUPPLEMENT_SOURCE_IDENTITY")
        parent=root
        for part in rel.parts[:-1]:
            parent=parent/part
            if parent.exists() or parent.is_symlink():
                pst=parent.lstat()
                if stat.S_ISLNK(pst.st_mode) or not stat.S_ISDIR(pst.st_mode): raise RuntimeError("SUPPLEMENT_PARENT_TYPE")
            else: parent.mkdir(mode=0o755)
        target=parent/rel.parts[-1]
        fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),row["mode"])
        h=hashlib.sha256(); size=0
        try:
            with src.open("rb") as inp:
                while True:
                    block=inp.read(1024*1024)
                    if not block: break
                    h.update(block); size+=len(block); view=memoryview(block)
                    while view:
                        wrote=os.write(fd,view)
                        if wrote<=0: raise RuntimeError("SUPPLEMENT_WRITE")
                        view=view[wrote:]
            os.fchmod(fd,row["mode"]); os.fsync(fd)
        finally: os.close(fd)
        if (h.hexdigest(),size)!=(row["sha256"],row["bytes"]): raise RuntimeError("SUPPLEMENT_DEST_IDENTITY")
        installed.append({"path":row["path"],"bytes":size,"sha256":h.hexdigest()})
    result={"schema":"hosted-native-test-supplement-install-v1","status":"TEST_BYTES_INSTALLED_NOT_EXECUTED",
            "manifest_sha256":expected_sha,"members":installed,"campaign_admission":False,"lambda_invoked":False}
    out=Path(receipt); out.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(out,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o600)
    with os.fdopen(fd,"wb") as f: f.write((json.dumps(result,sort_keys=True,indent=2)+"\n").encode()); f.flush(); os.fsync(f.fileno())
    return result
def main():
    p=argparse.ArgumentParser()
    for name in ("source-root","extracted","manifest","manifest-sha256","receipt"): p.add_argument("--"+name,required=True)
    a=p.parse_args()
    try: out=install(a.source_root,a.extracted,a.manifest,a.manifest_sha256,a.receipt)
    except Exception as exc: raise SystemExit("install_supplement: "+type(exc).__name__+":"+str(exc)[:300])
    print(out["status"])
if __name__=="__main__": main()
