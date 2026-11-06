"""Offline source17 remote-closure verifier; writes only after exact full-GET and member checks."""
import hashlib,importlib.util,io,json,stat,tarfile
from pathlib import Path
HERE=Path(__file__).resolve().parent; ROOT=HERE.parents[1]
PACK=Path("Q/source-seventeen-delta-v1/control-packet-v1")
DESC=PACK/"packet-descriptor-v9.json"; MAN=PACK/"manifest-v9.json"; AUD=PACK/"local-member-audit-v9.json"
ARC=PACK/"control-packet-v9.tar.gz"; REVIEW=PACK/"root-s3-preservation-review-v1.json"
REMOTE=PACK/"s3-full-readback-packet-descriptor-v9.json"; OUT=HERE/"composite-remote-closure-v10.json"
D_SHA="765c0a3864aa4bb5c0f120a9817d40a686806fda1bcf7acfcbc4c6b315575f9e"
M_SHA="ade8983463c67f1ec659514cde2fbada9aff791d48dcbbc97c425a464621fd14"
A_SHA="acbc344fdbfd89bdc7e582c864f48f2595eb7577fc89d75b8ddf19f7d69a4efa"
PARENT=Path("Q/source-delta-archive-v3/composite-remote-closure-v3.json")
ENV=Path("Q/execution-environment-closure-v1/packet-v2/s3-full-readback-packet-descriptor-v10.json")
PARENT_SHA="0f2b58ac2858ef4bc5861fbe4601003ce93265cdcc2c7ef585215946725bddf4"
ENV_SHA="ad7169fd3225af17182674ed79d383edfe67dd5f9d9ffdaace2fc735fc586f36"
FREEZE="99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
BUILD="2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
def sha(b): return hashlib.sha256(b).hexdigest()
def need(ok,s):
    if not ok: raise ValueError(s)
def read(rel,cap):
    p=ROOT/rel; cur=ROOT; parts=Path(rel).parts
    for i,x in enumerate(parts):
        cur=cur/x; st=cur.lstat()
        need(not stat.S_ISLNK(st.st_mode) and (i==len(parts)-1 or stat.S_ISDIR(st.st_mode)),"PATH:"+str(rel))
    need(stat.S_ISREG(st.st_mode) and st.st_size<=cap,"FILE_CAP:"+str(rel))
    b=p.read_bytes(); need(len(b)==st.st_size,"SHORT_READ:"+str(rel)); return b
def main():
    dr=read(DESC,2<<20); mr=read(MAN,8<<20); ar=read(AUD,8<<20); body=read(ARC,64<<20)
    rr=read(REVIEW,128<<10); pr=read(REMOTE,128<<10)
    d=json.loads(dr); m=json.loads(mr); a=json.loads(ar); review=json.loads(rr); proof=json.loads(pr)
    need(sha(dr)==D_SHA and sha(mr)==M_SHA and sha(body)==A_SHA,"PINNED_BODY")
    need(d["schema"]=="current-native-control-packet-descriptor-v9" and d["status"]=="FROZEN_LOCAL_PACKET_PENDING_ROOT_REVIEW","DESCRIPTOR_STATE")
    for key,raw in (("archive",body),("manifest",mr),("local_member_audit",ar)):
        need(d[key]["bytes"]==len(raw) and d[key]["sha256"]==sha(raw),"DESCRIPTOR_"+key)
    need(a["status"]=="ALL_MEMBERS_VERIFIED" and a["archive_sha256"]==A_SHA and a["manifest_sha256"]==M_SHA,"LOCAL_AUDIT")
    need(review["status"]=="ROOT_APPROVED_EXACT_SOURCE17_CONTROL_PACKET_S3_PRESERVATION_ONLY" and review["descriptor_sha256"]==D_SHA and review["lambda_invocation_authorized"] is False and review["deployment_authorized"] is False,"REVIEW")
    need(proof["status"]=="FULL_REMOTE_CONTROL_PACKET_AND_ALL_MEMBERS_VERIFIED" and proof["descriptor_sha256"]==D_SHA and proof["manifest_sha256"]==M_SHA and proof["sha256"]==A_SHA and proof["bytes"]==len(body) and proof["full_get"]=={"bytes":len(body),"sha256":A_SHA},"REMOTE_GET")
    ma=proof["member_audit"]; need(ma["all_members_verified"] is True and ma["member_count"]==len(m["files"])+1 and ma["raw_bytes"]==a["raw_bytes"],"REMOTE_MEMBERS")
    names={"manifest-v9.json"}|{"payload/"+r["path"] for r in m["files"]}
    with tarfile.open(fileobj=io.BytesIO(body),mode="r:gz") as tf:
        infos=tf.getmembers(); need(len(infos)==len(names) and {x.name for x in infos}==names,"OUTER_PATHSET")
        got={}
        for i in infos:
            need(i.isfile() and not i.issym() and not i.islnk(),"OUTER_TYPE")
            b=tf.extractfile(i).read(i.size+1); need(len(b)==i.size,"OUTER_SIZE"); got[i.name]=(b,i.mode)
    need(got["manifest-v9.json"]==(mr,0o644),"EMBEDDED_MANIFEST")
    for r in m["files"]:
        b,mode=got["payload/"+r["path"]]; need(len(b)==r["bytes"] and sha(b)==r["sha256"] and mode==r["mode"],"OUTER_MEMBER:"+r["path"])
    parent_raw=read(PARENT,128<<10); parent=json.loads(parent_raw); er=read(ENV,128<<10); env=json.loads(er)
    need(sha(parent_raw)==PARENT_SHA and parent["status"]=="CURRENT_SOURCE_BUILD_BYTES_PRESERVED_AND_VERIFIED_NOT_CAMPAIGN_ADMISSION","PARENT")
    need(env["status"]=="FULL_REMOTE_CONTROL_PACKET_AND_ALL_MEMBERS_VERIFIED" and env["full_get"]=={"bytes":249767532,"sha256":ENV_SHA},"ENV_GET")
    bp=ROOT/"Q/source-seventeen-delta-v1/prepare_source17_delta_v7.py"
    spec=importlib.util.spec_from_file_location("source17_v7",bp); need(spec and spec.loader,"BUILDER_IMPORT")
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); val=mod.validate(ROOT)
    need(sha(val["freeze_raw"])==FREEZE and sha(val["build_raw"])==BUILD and len(val["current"])==46001 and len(val["changed"])==8,"SOURCE_MAP")
    ir=read("Q/source-seventeen-delta-v1/package-v7/manifest-v7.json",8<<20); im=json.loads(ir)
    idr=read("Q/source-seventeen-delta-v1/package-v7/descriptor-v7.json",128<<10); idoc=json.loads(idr)
    inner_packet_path="Q/source-seventeen-delta-v1/package-v7/source17-delta-v7.tar.gz"; inner_packet_raw=read(inner_packet_path,64<<20)
    need(len(inner_packet_raw)==idoc["packet"]["bytes"] and sha(inner_packet_raw)==idoc["packet"]["sha256"],"INNER_PACKET_REF")
    proof_raw=pr
    result={"schema":"current-source-build-composite-remote-closure-v10","status":"CURRENT_SOURCE_BUILD_BYTES_PRESERVED_AND_VERIFIED_NOT_CAMPAIGN_ADMISSION",
      "base":parent["base"],"prior_composite":{"closure_ref":{"path":str(PARENT),"bytes":len(parent_raw),"sha256":sha(parent_raw)},"source_freeze_sha256":parent["successor"]["source_freeze"]["sha256"],"build_manifest_sha256":parent["successor"]["build_manifest"]["sha256"],"remote_packet_proof_ref":parent["outer_full_get"]["proof_ref"],"full_get_repeated":False},
      "source17_inner":{"descriptor_ref":{"path":"Q/source-seventeen-delta-v1/package-v7/descriptor-v7.json","bytes":len(idr),"sha256":sha(idr)},"manifest_ref":{"path":"Q/source-seventeen-delta-v1/package-v7/manifest-v7.json","bytes":len(ir),"sha256":sha(ir)},"packet":{"path":inner_packet_path,"bytes":len(inner_packet_raw),"sha256":sha(inner_packet_raw)},"changed_paths":val["changed"]},
      "successor":{"source_freeze":{"path":"evidence/source/freeze.json","bytes":len(val["freeze_raw"]),"sha256":FREEZE},"build_manifest":{"path":"evidence/build/manifest.json","bytes":len(val["build_raw"]),"sha256":BUILD},"source_member_count":46001,"composite_rows_sha256":im["successor"]["composite_rows_sha256"]},
      "root_preservation_review_ref":{"path":str(REVIEW),"bytes":len(rr),"sha256":sha(rr)},
      "finalizer_ref":{"path":Path(__file__).resolve().relative_to(ROOT).as_posix(),"bytes":Path(__file__).stat().st_size,"sha256":sha(Path(__file__).read_bytes())},
      "outer_full_get":{"descriptor_ref":{"path":str(DESC),"bytes":len(dr),"sha256":D_SHA},"manifest_ref":{"path":str(MAN),"bytes":len(mr),"sha256":M_SHA},"local_member_audit_ref":{"path":str(AUD),"bytes":len(ar),"sha256":sha(ar)},"proof_ref":{"path":str(REMOTE),"bytes":len(pr),"sha256":sha(pr)},"bucket":proof["bucket"],"key":proof["key"],"etag":proof["etag"],"version_id":proof.get("version_id"),"request_id":proof["get_request_id"],"bytes":len(body),"sha256":A_SHA,"member_count":ma["member_count"],"all_members_verified":True,"nested_source_delta_members_verified":True},
      "execution_environment":{"archive_sha256":ENV_SHA,"full_get_sha256":env["full_get"]["sha256"],"full_get_bytes":env["full_get"]["bytes"],"remote_proof_ref":{"path":str(ENV),"bytes":len(er),"sha256":sha(er)}},
      "layering":{"base_source_members":45999,"source17_delta_paths":8,"final_source_members":46001,"all_composite_rows_recomputed":True},
      "campaign_admission":False,"deployment_authorized":False,"native_recompiled":False,"lambda_invoked":False}
    def check_refs(value):
        if isinstance(value,dict):
            if {"path","bytes","sha256"} <= value.keys():
                raw=read(value["path"],64<<20)
                need(len(raw)==value["bytes"] and sha(raw)==value["sha256"],"EMITTED_REF:"+value["path"])
            for child in value.values(): check_refs(child)
        elif isinstance(value,list):
            for child in value: check_refs(child)
    check_refs(result)
    out=(json.dumps(result,sort_keys=True,indent=2)+"\n").encode()
    need(not OUT.exists() and not OUT.is_symlink(),"OUTPUT_EXISTS")
    OUT.write_bytes(out)
    print(json.dumps({"status":result["status"],"path":str(OUT.relative_to(ROOT)),"bytes":len(out),"sha256":sha(out),"source_member_count":46001,"outer_member_count":ma["member_count"]},sort_keys=True))
if __name__=="__main__": main()
