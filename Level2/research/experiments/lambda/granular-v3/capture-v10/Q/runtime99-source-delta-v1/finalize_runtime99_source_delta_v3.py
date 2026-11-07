"""Offline finalizer for an independently completed runtime99 packet readback.

This script performs no network calls. It accepts only an existing review and
full-GET proof, rechecks local packet bytes and every tar member, then writes a
new closure record. It does not establish qualification or campaign admission.
"""
from __future__ import annotations
import argparse, hashlib, io, json, stat, tarfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
PACK=ROOT/"Q/runtime99-source-delta-v1/control-packet-v3"
EXPECTED_FREEZE="a4e62859da4a348e8545dea37e828e1d2c9d782ae6d436412480d91dfbb9672c"
EXPECTED_BUILD="49420951b6d9fc65386337fc03269bebefb1cc0ecadcc286d39e69635a63caf1"
BASE_CLOSURE=ROOT/"Q/source-seventeen-delta-v1/composite-remote-closure-v10.json"
BASE_SHA="1b71586b410396cb132b0d89d61b4154f59e3091534052467a5ba782793f2a5f"
OUT=ROOT/"Q/runtime99-source-delta-v1/composite-remote-closure-v3.json"
MAX=64*1024*1024

def sha(b):return hashlib.sha256(b).hexdigest()
def need(ok,msg):
    if not ok:raise ValueError(msg)
def read(p,cap):
    p=Path(p); st=p.lstat();need(not stat.S_ISLNK(st.st_mode) and stat.S_ISREG(st.st_mode) and st.st_size<=cap,"FILE_TYPE_OR_CAP:"+str(p))
    b=p.read_bytes();need(len(b)==st.st_size,"SHORT_READ:"+str(p));return b
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--remote-proof",type=Path,required=True,help="locally recorded, independently generated full-GET proof")
    ap.add_argument("--preservation-review",type=Path,required=True,help="root review bound to the exact packet descriptor")
    args=ap.parse_args()
    need(not OUT.exists() and not OUT.is_symlink(),"OUTPUT_EXISTS")
    desc_raw=read(PACK/"descriptor-v3.json",256*1024);man_raw=read(PACK/"manifest-v3.json",4*1024*1024);audit_raw=read(PACK/"local-audit-v3.json",4*1024*1024)
    d,m,a=map(json.loads,(desc_raw,man_raw,audit_raw))
    archive=read(PACK/d["archive"]["path"],MAX)
    need(d.get("schema")=="runtime99-control-packet-descriptor-v3" and d.get("status")=="LOCAL_PACKET_VERIFIED_PENDING_REMOTE_READBACK","DESCRIPTOR_STATE")
    need(d.get("source_freeze_sha256")==EXPECTED_FREEZE and d.get("build_manifest_sha256")==EXPECTED_BUILD,"DESCRIPTOR_SOURCE_BINDING")
    need(len(archive)==d["archive"]["bytes"] and sha(archive)==d["archive"]["sha256"],"LOCAL_ARCHIVE_IDENTITY")
    need(sha(man_raw)==d["manifest"]["sha256"] and sha(audit_raw)==d["local_audit"]["sha256"],"LOCAL_METADATA_IDENTITY")
    need(a.get("status")=="ALL_MEMBERS_VERIFIED" and a.get("archive_sha256")==sha(archive),"LOCAL_AUDIT_STATUS")
    review_raw=read(args.preservation_review,512*1024);proof_raw=read(args.remote_proof,512*1024)
    review,proof=json.loads(review_raw),json.loads(proof_raw)
    need(review.get("status")=="ROOT_APPROVED_RUNTIME99_SOURCE_DELTA_ARCHIVAL_ONLY" and review.get("campaign_admission") is False and review.get("deployment_authorized") is False,"PRESERVATION_REVIEW")
    need(review.get("descriptor_sha256")==sha(desc_raw),"REVIEW_DESCRIPTOR_BINDING")
    need(proof.get("status")=="FULL_REMOTE_CONTROL_PACKET_AND_ALL_MEMBERS_VERIFIED","REMOTE_PROOF_STATUS")
    need(proof.get("descriptor_sha256")==sha(desc_raw) and proof.get("manifest_sha256")==sha(man_raw),"REMOTE_PROOF_METADATA_BINDING")
    need(proof.get("full_get")=={"bytes":len(archive),"sha256":sha(archive)} and proof.get("bytes")==len(archive) and proof.get("sha256")==sha(archive),"REMOTE_FULL_GET_IDENTITY")
    need(proof.get("member_audit",{}).get("all_members_verified") is True and proof["member_audit"].get("member_count")==a["member_count"],"REMOTE_MEMBER_AUDIT")
    expected={r["path"]:r for r in m["files"]}
    with tarfile.open(fileobj=io.BytesIO(archive),mode="r:gz") as tf:
        infos=tf.getmembers();need(len(infos)==len(expected)+1 and {i.name for i in infos}==set(expected)|{"manifest-v3.json"},"PACKET_MEMBER_SET")
        got={}
        for i in infos:
            need(i.isfile() and not i.issym() and not i.islnk(),"PACKET_MEMBER_TYPE")
            b=tf.extractfile(i).read(i.size+1);need(len(b)==i.size,"PACKET_MEMBER_SIZE");got[i.name]=(b,i.mode)
        need(got["manifest-v3.json"]==(man_raw,0o644),"EMBEDDED_MANIFEST")
        for row in m["files"]:
            b,mode=got[row["path"]];need(len(b)==row["bytes"] and sha(b)==row["sha256"] and mode==row["mode"],"MEMBER_HASH:"+row["path"])
    base_raw=read(BASE_CLOSURE,256*1024);base=json.loads(base_raw)
    need(sha(base_raw)==BASE_SHA and base.get("status")=="CURRENT_SOURCE_BUILD_BYTES_PRESERVED_AND_VERIFIED_NOT_CAMPAIGN_ADMISSION","BASE_CLOSURE_IDENTITY")
    result={"schema":"runtime99-source-delta-remote-closure-v3","status":"SOURCE_DELTA_BYTES_PRESERVED_AND_FULLY_READBACK_VERIFIED_NOT_FULL_QUALIFICATION","base_composite_closure":{"path":"Q/source-seventeen-delta-v1/composite-remote-closure-v10.json","bytes":len(base_raw),"sha256":sha(base_raw)},"source_freeze_sha256":EXPECTED_FREEZE,"build_manifest_sha256":EXPECTED_BUILD,"source_member_count":46004,"changed_path_count":12,"packet":{"descriptor_sha256":sha(desc_raw),"manifest_sha256":sha(man_raw),"archive_bytes":len(archive),"archive_sha256":sha(archive),"bucket":proof.get("bucket"),"key":proof.get("key"),"etag":proof.get("etag"),"version_id":proof.get("version_id"),"get_request_id":proof.get("get_request_id"),"all_members_verified":True},"review_sha256":sha(review_raw),"remote_proof_sha256":sha(proof_raw),"campaign_admission":False,"deployment_authorized":False,"full_qualification_claim":False,"native_recompiled_by_archiver":False,"lambda_invoked":False}
    out=(json.dumps(result,sort_keys=True,indent=2)+"\n").encode()
    with OUT.open("xb") as f:f.write(out);f.flush()
    print(json.dumps({"status":result["status"],"path":str(OUT.relative_to(ROOT)),"bytes":len(out),"sha256":sha(out)},sort_keys=True))
if __name__=="__main__":main()
