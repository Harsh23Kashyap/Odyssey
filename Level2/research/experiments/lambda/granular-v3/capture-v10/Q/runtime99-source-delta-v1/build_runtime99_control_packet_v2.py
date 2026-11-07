"""Build a local, bounded review packet around the runtime99 source delta.

Local only. This candidate has no uploader or cloud client. A later independently
reviewed preservation step may consume its descriptor.
"""
from __future__ import annotations
import argparse, gzip, hashlib, io, json, stat, tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
PKG = ROOT / "Q/runtime99-source-delta-v1/package-v2"
OUT = ROOT / "Q/runtime99-source-delta-v1/control-packet-v2"
MAX_RAW = 96 * 1024 * 1024
MAX_GZIP = 48 * 1024 * 1024
EXPECTED_FREEZE = "a4e62859da4a348e8545dea37e828e1d2c9d782ae6d436412480d91dfbb9672c"
EXPECTED_BUILD = "49420951b6d9fc65386337fc03269bebefb1cc0ecadcc286d39e69635a63caf1"
V18 = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/wip-v18"
REVIEW = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/source-transition-root-review-v1.json"

def sha(b): return hashlib.sha256(b).hexdigest()
def need(ok, code):
    if not ok: raise ValueError(code)
def read_path(rel, cap):
    p = Path(rel); need(not p.is_absolute() and ".." not in p.parts and "\\" not in rel, "UNSAFE_PATH")
    at = ROOT
    for i, part in enumerate(p.parts):
        at = at / part; st = at.lstat()
        need(not stat.S_ISLNK(st.st_mode) and (i == len(p.parts)-1 or stat.S_ISDIR(st.st_mode)), "SYMLINK_OR_PATH_TYPE:"+rel)
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "FILE_CAP:"+rel)
    body = at.read_bytes(); need(len(body) == st.st_size, "SHORT_READ:"+rel)
    return body

def build():
    need(not OUT.exists() and not OUT.is_symlink(), "OUTPUT_EXISTS")
    dr = read_path("Q/runtime99-source-delta-v1/package-v2/descriptor-v2.json", 128*1024)
    mr = read_path("Q/runtime99-source-delta-v1/package-v2/manifest-v2.json", 4*1024*1024)
    ar = read_path("Q/runtime99-source-delta-v1/package-v2/local-audit-v2.json", 4*1024*1024)
    d, m, audit = json.loads(dr), json.loads(mr), json.loads(ar)
    inner = read_path("Q/runtime99-source-delta-v1/package-v2/"+d["archive"]["path"], MAX_GZIP)
    build = read_path("evidence/build/manifest.json", 2*1024*1024)
    need(sha(build) == EXPECTED_BUILD and len(build) == 12278, "CANONICAL_BUILD_PENDING_OR_MISMATCH")
    need(d["source_freeze_sha256"] == EXPECTED_FREEZE and d["build_manifest_sha256"] == EXPECTED_BUILD, "SOURCE_DELTA_BINDING")
    need(d.get("schema") == "runtime99-source-delta-descriptor-v2" and sha(mr) == d["manifest"]["sha256"] and sha(ar) == d["local_audit"]["sha256"], "PACKAGE_CONTROL_BINDING")
    need(sha(inner) == d["archive"]["sha256"] and len(inner) == d["archive"]["bytes"], "INNER_ARCHIVE_BINDING")
    need(audit["status"] == "ALL_MEMBERS_VERIFIED" and audit["archive_sha256"] == sha(inner), "LOCAL_AUDIT_STATUS")
    review = read_path(REVIEW, 2*1024*1024)
    review_doc = json.loads(review)
    need(review_doc.get("campaign_admission") is False and review_doc.get("deployment_authorized") is False and review_doc.get("scientific_qualification_reuse") is False, "ROOT_REVIEW_FLAGS")
    need(review_doc.get("status") == "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION", "ROOT_REVIEW_STATUS")
    files = [
        ("payload/runtime99-source-delta-v2.tar.gz", inner, 0o644),
        ("payload/descriptor-v2.json", dr, 0o644),
        ("payload/manifest-v2.json", mr, 0o644),
        ("payload/local-audit-v2.json", ar, 0o644),
        ("proofs/"+REVIEW, review, 0o644),
        ("proofs/evidence/build/manifest.json", build, 0o644),
    ]
    total = sum(len(b) for _,b,_ in files); need(total <= MAX_RAW, "RAW_PACKET_CAP")
    rows = [{"path": n, "bytes": len(b), "mode": mode, "sha256": sha(b)} for n,b,mode in files]
    manifest = {"schema":"runtime99-source-delta-control-packet-manifest-v2", "status":"LOCAL_PACKET_VERIFIED_PENDING_REMOTE_READBACK", "files":rows, "member_count":len(rows), "raw_bytes":total, "source_freeze_sha256":EXPECTED_FREEZE, "build_manifest_sha256":EXPECTED_BUILD, "source_delta_archive_sha256":sha(inner), "root_transition_review_sha256":sha(review), "campaign_admission":False, "deployment_authorized":False, "full_qualification_claim":False, "lambda_invoked":False}
    manifest_raw = (json.dumps(manifest,sort_keys=True,indent=2)+"\n").encode()
    OUT.mkdir(parents=True, exist_ok=False)
    archive=OUT/"runtime99-control-packet-v2.tar.gz"
    with archive.open("xb") as out:
        with gzip.GzipFile(filename="",mode="wb",fileobj=out,mtime=0) as gz:
            with tarfile.open(fileobj=gz,mode="w") as tf:
                def add(name, body, mode):
                    ti=tarfile.TarInfo(name);ti.size=len(body);ti.mode=mode;ti.uid=ti.gid=ti.mtime=0;ti.uname=ti.gname="";tf.addfile(ti,io.BytesIO(body))
                add("manifest-v2.json",manifest_raw,0o644)
                for n,b,mode in files: add(n,b,mode)
    body=archive.read_bytes();need(len(body)<=MAX_GZIP,"COMPRESSED_PACKET_CAP")
    audited=[]
    with tarfile.open(archive,"r:gz") as tf:
        infos=tf.getmembers();expected={"manifest-v2.json":(manifest_raw,0o644),**{n:(b,mode) for n,b,mode in files}}
        need(len(infos)==len(expected) and {i.name for i in infos}==set(expected),"OUTER_MEMBER_SET")
        for i in infos:
            need(i.isfile() and not i.issym() and not i.islnk(),"OUTER_MEMBER_TYPE")
            b,mode=expected[i.name];actual=tf.extractfile(i).read(len(b)+1)
            need(i.mode==mode and len(actual)==len(b) and sha(actual)==sha(b),"OUTER_MEMBER_BODY")
            audited.append({"path":i.name,"bytes":len(actual),"mode":i.mode,"sha256":sha(actual)})
    audit2={"schema":"runtime99-control-packet-local-audit-v2","status":"ALL_MEMBERS_VERIFIED","archive_bytes":len(body),"archive_sha256":sha(body),"manifest_sha256":sha(manifest_raw),"member_count":len(audited),"members":audited}
    audit2raw=(json.dumps(audit2,sort_keys=True,indent=2)+"\n").encode()
    desc={"schema":"runtime99-control-packet-descriptor-v2","status":"LOCAL_PACKET_VERIFIED_PENDING_REMOTE_READBACK","archive":{"path":archive.name,"bytes":len(body),"sha256":sha(body)},"manifest":{"path":"manifest-v2.json","bytes":len(manifest_raw),"sha256":sha(manifest_raw)},"local_audit":{"path":"local-audit-v2.json","bytes":len(audit2raw),"sha256":sha(audit2raw)},"source_freeze_sha256":EXPECTED_FREEZE,"build_manifest_sha256":EXPECTED_BUILD,"source_delta_archive_sha256":sha(inner),"campaign_admission":False,"deployment_authorized":False,"full_qualification_claim":False,"lambda_invoked":False}
    for name,raw in (("manifest-v2.json",manifest_raw),("local-audit-v2.json",audit2raw),("descriptor-v2.json",(json.dumps(desc,sort_keys=True,indent=2)+"\n").encode())):
        with (OUT/name).open("xb") as f: f.write(raw);f.flush()
    return {"status":audit2["status"],"descriptor":str((OUT/"descriptor-v1.json").relative_to(ROOT)),"archive_bytes":len(body),"archive_sha256":sha(body)}

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("--prepare",action="store_true");args=ap.parse_args()
    if not args.prepare: print("REFUSED: pass --prepare to create a local packet; no files written");return 2
    print(json.dumps(build(),sort_keys=True));return 0
if __name__=="__main__": raise SystemExit(main())
