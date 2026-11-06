"""Bounded v3 source delta over the remotely verified 0d4c composite.

Reuses the prior immutable full-readback closures; it never downloads the 487 MB
base archive again and never performs cloud, deployment, query, or source writes.
"""
from __future__ import annotations
import argparse, gzip, hashlib, importlib.util, io, json, os, stat, tarfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
V1=ROOT/"Q/source-delta-archive-v1"
V2=ROOT/"Q/source-delta-archive-v2"
PREV_CLOSURE_SHA="3f00db0d95dd79332e6c4a1c4643b2e6218d45578409f61d60089783fe0456ab"
V2_OUTER_SHA="906a22b2643a5663a77d5e3a20ddc30fd76f38924cb2f4bd80216228e83847b8"
V2_PACKET_SHA="9b3af271adbc18c5f75b80c067f06e00a69eaab3de3d913556ffdf1c0947f0c8"
V2_MANIFEST_SHA="a6f259ba59ddb9c1e3d69804a194dbf5d29d628bbd8f279e8ff5eb355570a054"
V2_OUTER_MANIFEST_SHA="e0f1eb49282786cb83352f994c73c587615ceef008904b7607fd441bd295531a"
V2_OUTER_PROOF_SHA="5ef31f5d1b63394aaa9936348f3e90048df4f3ba650a253dce9b937ae4c4b096"
V2_LOCAL_AUDIT_SHA="c0c3577433aa7653f1dcd0ce6e2500ce73c47bdf5b2f27ef6a63a41bb1710d1c"
BASE_FREEZE="7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d"
BASE_BUILD="4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17"
OLD_FREEZE="0d4c9c65814f0bd813dc2a62509adb3e60bd87477e1f64a0fa9daf783a61d847"
OLD_BUILD="fdc14d5fda338005560eea7e91c74d4034c96609e36f2bd7a53c51e265c78ea1"
TARGET_FREEZE="551bea9dfff1b32bdbfe7fe1531cb9009a4797bcb40563885949c106c588a4b0"
TARGET_BUILD="e2a178a23c76b881cfd607a17c5a8d742ef9e7222ff8b79c5bbd5b83d15e0cfb"
AUTHORITY_SHA="12fed5feae311cbf2f45a78c0e29c1541b301a0a06a8e140e062f8a7e7250322"
SOURCE16_DECISION="evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/controller-config-native-bridge-v1/root-source-sixteen-v5-decision-approved-v1.json"
SOURCE16_MANIFEST="evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/controller-config-native-bridge-v1/issued-source-sixteen-v5/manifest.json"
SOURCE16_TOOL="evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/controller-config-native-bridge-v1/source_sixteen_v3.py"
SOURCE16_TOOL_SHA="d0bfffdbfde152d44b746332a4df42bf738ba50c265c45940120f7e06bb627d5"
EXPECTED_CHANGED={
"config/model-protocol.json","python/campaign.py","python/controller.py",
"python/current_native_qualification_transition.py",
"python/hosted_native_adoption/hosted_native_adoption_candidate.py",
"python/local_native_qualification_compatibility.py",
"python/model_production_adapter/analysis/model-protocol.json",
"python/model_production_adapter/runtime/adapter-pins.json",
"python/model_production_adapter/runtime/core.py",
"python/model_production_adapter/runtime/schema4.py","python/models.py",
"python/readiness_budget_epoch_admission.py","python/readiness_budget_epoch_policy.py",
"python/readiness_cell_cap_extension.py","tests/test_readiness_budget_epoch_admission.py",
"tests/test_readiness_budget_epoch_policy.py"}

def need(ok,code):
    if not ok: raise ValueError(code)
def sha(b): return hashlib.sha256(b).hexdigest()
def canonical_sha(rows):
    return sha(json.dumps(rows,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode())
def read_regular(root,rel,cap):
    p=Path(rel); need(not p.is_absolute() and ".." not in p.parts and "\\" not in str(rel),"UNSAFE_PATH")
    at=root
    for part in p.parts:
        at=at/part
        st=at.lstat(); need(not stat.S_ISLNK(st.st_mode),"SYMLINK_PATH:"+str(rel))
    st=at.lstat(); need(stat.S_ISREG(st.st_mode),"REGULAR_FILE_REQUIRED:"+str(rel))
    need(st.st_size<=cap,"FILE_TOO_LARGE:"+str(rel)); raw=at.read_bytes()
    need(len(raw)==st.st_size,"SHORT_READ:"+str(rel))
    return raw
def ref(root,rel,cap):
    raw=read_regular(root,rel,cap);return {"path":str(rel),"bytes":len(raw),"sha256":sha(raw)},raw
def load_py(name,path):
    s=importlib.util.spec_from_file_location(name,path);need(s is not None and s.loader is not None,"IMPORT_FAILED")
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def verify_tar_members(packet_path, rows, controls):
    expected={r["archive_member"]:r for r in rows}
    expected.update({name:{"bytes":len(raw),"sha256":sha(raw),"mode":mode} for name,raw,mode in controls})
    with tarfile.open(packet_path,"r:gz") as tf:
        infos=tf.getmembers(); need(len(infos)==len(expected) and {x.name for x in infos}==set(expected),"TAR_PATHSET")
        bodies={}
        for info in infos:
            r=expected[info.name];need(info.isfile() and not info.issym() and not info.islnk(),"TAR_MEMBER_TYPE")
            b=tf.extractfile(info).read(r["bytes"]+1)
            need(len(b)==r["bytes"] and sha(b)==r["sha256"] and info.mode==r["mode"],"TAR_MEMBER_IDENTITY:"+info.name)
            if info.name.startswith("controls/"): bodies[info.name]=b
    return bodies

def validate_previous(root):
    prev_ref,prev_raw=ref(root,"Q/source-delta-archive-v2/composite-remote-closure-v2.json",65536)
    prev=json.loads(prev_raw)
    need(prev_ref["sha256"]==PREV_CLOSURE_SHA and prev["status"]=="CURRENT_SOURCE_BUILD_BYTES_PRESERVED_AND_VERIFIED_NOT_CAMPAIGN_ADMISSION","PREVIOUS_CLOSURE")
    need(prev["base"]["source_freeze_sha256"]==BASE_FREEZE and prev["base"]["build_manifest_sha256"]==BASE_BUILD,"BASE_CLOSURE_BINDING")
    need(prev["successor"]["source_freeze"]["sha256"]==OLD_FREEZE and prev["successor"]["build_manifest"]["sha256"]==OLD_BUILD and prev["successor"]["source_member_count"]==46001,"PREVIOUS_SUCCESSOR_BINDING")
    need(prev["outer_full_get"]["sha256"]==V2_OUTER_SHA and prev["outer_full_get"]["all_members_verified"] is True,"PREVIOUS_OUTER_GET")
    v2=load_py("source_delta_v2_for_v3",root/"Q/source-delta-archive-v2/build_delta_v2.py")
    prior=v2.verify_base_and_v1()
    outer=prev["outer_full_get"]
    for rel,key in ((outer["descriptor_ref"]["path"],"descriptor"),(outer["proof_ref"]["path"],"proof")):
        want=outer["descriptor_ref" if key=="descriptor" else "proof_ref"]
        rr,raw=ref(root,rel,65536);need(rr["sha256"]==want["sha256"] and len(raw)==want["bytes"],"V2_OUTER_PROOF_REF")
    outer_manifest_path="Q/source-delta-archive-v2/control-packet-v2/manifest-v7.json"
    omr,omraw=ref(root,outer_manifest_path,2*1024*1024);need(omr["sha256"]==V2_OUTER_MANIFEST_SHA,"V2_OUTER_MANIFEST")
    outer_manifest=json.loads(omraw)
    local_path="Q/source-delta-archive-v2/control-packet-v2/local-member-audit-v7.json"
    lar,laraw=ref(root,local_path,2*1024*1024);need(lar["sha256"]==V2_LOCAL_AUDIT_SHA,"V2_OUTER_LOCAL_AUDIT")
    local=json.loads(laraw);need(local["status"]=="ALL_MEMBERS_VERIFIED" and local["member_count"]==22,"V2_OUTER_LOCAL_STATUS")
    audit_by_path={r["path"]:r for r in local["members"]}
    need(set(audit_by_path)=={"manifest-v7.json"}|{"payload/"+r["path"] for r in outer_manifest["files"]},"V2_OUTER_AUDIT_PATHSET")
    for row in outer_manifest["files"]:
        raw=read_regular(root,row["path"],80*1024*1024)
        st=(root/row["path"]).stat();audit=audit_by_path["payload/"+row["path"]]
        need(len(raw)==row["bytes"] and sha(raw)==row["sha256"] and stat.S_IMODE(st.st_mode)==row["mode"]
             and audit["bytes"]==len(raw) and audit["sha256"]==sha(raw) and audit["mode"]==row["mode"],"V2_OUTER_FILE:"+row["path"])
    audit_manifest=audit_by_path["manifest-v7.json"]
    need(audit_manifest["bytes"]==len(omraw) and audit_manifest["sha256"]==sha(omraw),"V2_OUTER_AUDIT_MANIFEST")
    outer_archive=prev["outer_full_get"]
    ar,araw=ref(root,"Q/source-delta-archive-v2/control-packet-v2/control-packet-v7.tar.gz",32*1024*1024)
    need(ar["bytes"]==outer_archive["bytes"] and ar["sha256"]==V2_OUTER_SHA,"V2_OUTER_ARCHIVE")
    v2manifest_ref,v2manifest_raw=ref(root,"Q/source-delta-archive-v2/package-v1/manifest-v2.json",256*1024)
    need(v2manifest_ref["sha256"]==V2_MANIFEST_SHA,"V2_DELTA_MANIFEST")
    vm=json.loads(v2manifest_raw);packet_ref,packet_raw=ref(root,"Q/source-delta-archive-v2/package-v1/source-delta-v2.tar.gz",16*1024*1024)
    need(packet_ref["sha256"]==V2_PACKET_SHA and packet_ref["sha256"]==vm["packet"]["sha256"],"V2_DELTA_PACKET")
    rows=vm["overlay_members"]+vm["proof_members"]
    expected={r["archive_member"]:r for r in rows}
    control_names={"evidence/source/freeze.json","evidence/build/manifest.json"}
    bodies={}
    with tarfile.open(root/"Q/source-delta-archive-v2/package-v1/source-delta-v2.tar.gz","r:gz") as tf:
        infos=tf.getmembers()
        need(len(infos)==len(expected)+len(control_names)
             and {i.name for i in infos}==set(expected)|control_names,"V2_DELTA_PATHSET")
        for info in infos:
            need(info.isfile() and not info.issym() and not info.islnk(),"V2_DELTA_MEMBER_TYPE")
            if info.name in control_names:
                cap=20*1024*1024 if info.name.endswith("freeze.json") else 2*1024*1024
                need(info.mode==0o644 and info.size<=cap,"V2_DELTA_CONTROL_MODE_OR_SIZE")
                body=tf.extractfile(info).read(info.size+1)
                required=OLD_FREEZE if info.name.endswith("freeze.json") else OLD_BUILD
                need(len(body)==info.size and sha(body)==required,"V2_DELTA_CONTROL_SHA")
                bodies[info.name]=body
            else:
                row=expected[info.name];body=tf.extractfile(info).read(row["bytes"]+1)
                need(len(body)==row["bytes"] and sha(body)==row["sha256"]
                     and info.mode==row["mode"],"V2_DELTA_MEMBER_SHA:"+info.name)
    oldfreeze=json.loads(bodies["evidence/source/freeze.json"])
    oldbuild=json.loads(bodies["evidence/build/manifest.json"])
    need(sha(bodies["evidence/source/freeze.json"])==OLD_FREEZE and sha(bodies["evidence/build/manifest.json"])==OLD_BUILD,"V2_CONTROLS")
    need(oldbuild.get("source_freeze_sha256")==OLD_FREEZE,"V2_BUILD_CONTROL")
    composite,_,_=v2.compose(prior["base_rows"],prior["v1_rows"],oldfreeze["artifacts"],prior["v1_manifest_object"])
    rows0={r["path"]:{"bytes":r["bytes"],"sha256":r["sha256"]} for r in oldfreeze["artifacts"]}
    rowsc=[{"path":p,**rows0[p]} for p in sorted(rows0)]
    need(composite==rows0 and canonical_sha(rowsc)==prev["successor"]["composite_rows_sha256"]
         and len(rowsc)==46001 and vm["successor"]["composite_rows_sha256"]==canonical_sha(rowsc),"V2_COMPOSITE_MAP")
    need(vm["successor"]["source_freeze_ref"]["sha256"]==OLD_FREEZE and vm["successor"]["build_manifest_ref"]["sha256"]==OLD_BUILD,"V2_MANIFEST_CONTROL_BINDING")
    return {"prior_rows":rows0,"prior_freeze":bodies["evidence/source/freeze.json"],
            "prior_build":bodies["evidence/build/manifest.json"],
            "closure_ref":prev_ref,"outer_manifest":omr,"outer_local_audit":lar,
            "outer_archive":ar,"v2_manifest":v2manifest_ref,"v2_packet":packet_ref,
            "base_refs":{k:prior[k] for k in ("base_descriptor","base_manifest","base_remote_proof")},
            "v1_refs":{k:prior[k] for k in ("v1_closure","v1_delta_manifest","v1_delta_packet","v1_outer_manifest","v1_outer_remote_proof","v1_outer_archive")}}

def validate_current(root,freeze_raw,build_raw,prior_rows):
    need(sha(freeze_raw)==TARGET_FREEZE and sha(build_raw)==TARGET_BUILD,"TARGET_FREEZE_OR_BUILD")
    freeze=json.loads(freeze_raw);build=json.loads(build_raw)
    need(len(freeze.get("artifacts",[]))==46001 and freeze.get("status")=="FROZEN","TARGET_FREEZE_SHAPE")
    need(build.get("source_freeze_sha256")==TARGET_FREEZE,"BUILD_FREEZE_BINDING")
    gatepath=root/"python/current_native_qualification_transition.py"
    gate=load_py("current_native_source_gate_for_delta_v3",gatepath)
    alloc=json.loads(read_regular(root,"config/telemetry-allocation-contract-v2.json",2*1024*1024))
    transition=gate.verify(root,alloc)
    need(transition.get("status")=="QUALIFIED_NATIVE_READINESS_SOURCE_TRANSITION"
         and transition.get("campaign_admission") is False and transition.get("deployment_authorized") is False,"NATIVE_TRANSITION_GATE")
    dec_ref,dec_raw=ref(root,SOURCE16_DECISION,65536);dec=json.loads(dec_raw)
    mani_ref,mani_raw=ref(root,SOURCE16_MANIFEST,65536);mani=json.loads(mani_raw)
    tool_ref,tool_raw=ref(root,SOURCE16_TOOL,128*1024);need(tool_ref["sha256"]==SOURCE16_TOOL_SHA,"SOURCE16_TOOL")
    need(dec["status"]=="ROOT_REVIEWED_INERT_SIXTEEN_CANONICAL_BRIDGE_SOURCE"
         and dec["authority_sha256"]==AUTHORITY_SHA
         and dec["authority_issuance_authorized"] is True and dec["install_authorized"] is True
         and dec["cap_activation_authorized"] is False and dec["deployment_authorized"] is False
         and dec["query_dispatch_authorized"] is False,"SOURCE16_DECISION")
    need(mani["status"]=="ROOT_ISSUED_SIXTEEN_SOURCE_PINNED_NOT_INSTALLED"
         and mani["authority_sha256"]==AUTHORITY_SHA and len(mani["files"])==16,"SOURCE16_MANIFEST")
    authority_path=gate.AUTHORITY_PATH
    auth_ref,auth_raw=ref(root,authority_path,128*1024)
    need(auth_ref["sha256"]==AUTHORITY_SHA and json.loads(auth_raw)["status"]=="ROOT_APPROVED_NATIVE_READINESS_EPOCH_AUTHORITY","SOURCE16_AUTHORITY")
    target={r["path"]:{"bytes":r["bytes"],"sha256":r["sha256"]} for r in freeze["artifacts"]}
    changed={p for p in prior_rows.keys()&target.keys() if prior_rows[p]!=target[p]}
    added=set(target)-set(prior_rows);removed=set(prior_rows)-set(target)
    expected={r["path"] for r in mani["files"]}
    need(bool(changed) and changed<=expected and expected=={r["path"] for r in mani["files"]}
         and not added and not removed,"SOURCE16_DELTA_SET")
    rebuilt=dict(prior_rows);rebuilt.update({p:target[p] for p in changed})
    need(rebuilt==target,"SOURCE16_COMPOSITE_APPLICATION")
    for row in mani["files"]:
        rel=row["path"];live=read_regular(root,rel,2*1024*1024);staged=read_regular(root,row["after"]["path"],2*1024*1024)
        actual=target[rel]
        need(len(live)==row["after"]["bytes"] and sha(live)==row["after"]["sha256"]
             and staged==live and actual=={"bytes":len(live),"sha256":sha(live)},"SOURCE16_BODY:"+rel)
    proof_paths=[SOURCE16_DECISION,SOURCE16_MANIFEST,SOURCE16_TOOL,authority_path,
                 gate.CANDIDATE_PATH,gate.REVIEW_PATH]
    proofs=[]
    for p in proof_paths:
        pr,_=ref(root,p,2*1024*1024);proofs.append(pr)
    binding=transition.get("binding")
    need(isinstance(binding,dict) and isinstance(binding.get("proof_refs"),list),"TRANSITION_PROOF_REFS")
    proofs.extend(binding["proof_refs"])
    for name in ("verify-local","freeze-source","build"):
        gate_raw=read_regular(root,"evidence/gates/"+name+".json",65536);g=json.loads(gate_raw)
        terminal_raw=read_regular(root,g["receipt_path"],4*1024*1024);t=json.loads(terminal_raw)
        need(g["receipt_sha256"]==sha(terminal_raw) and t.get("status")=="SUCCEEDED" and t.get("exit_code")==0,"CANONICAL_GATE:"+name)
        if name=="freeze-source":need(any(x.get("path")=="evidence/source/freeze.json" and x.get("sha256")==TARGET_FREEZE for x in t.get("outputs",[])),"FREEZE_OUTPUT")
        if name=="build":need(any(x.get("path")=="evidence/build/manifest.json" and x.get("sha256")==TARGET_BUILD for x in t.get("outputs",[])),"BUILD_OUTPUT")
        gate_ref={"path":"evidence/gates/"+name+".json","bytes":len(gate_raw),"sha256":sha(gate_raw)}
        term_ref={"path":g["receipt_path"],"bytes":len(terminal_raw),"sha256":sha(terminal_raw)}
        proofs.extend([gate_ref,term_ref])
    return {"transition_status":transition["status"],"changed_paths":sorted(changed),
            "added_paths":[],"removed_paths":[],"proof_refs":proofs}

def add_tar(tf,name,raw,mode):
    info=tarfile.TarInfo(name);info.size=len(raw);info.mode=mode;info.uid=info.gid=0;info.uname=info.gname="";info.mtime=0
    tf.addfile(info,io.BytesIO(raw))
def materialize(root,output):
    root=Path(root).resolve();output=Path(output);output=output if output.is_absolute() else root/output
    need(output.is_relative_to((root/"Q").resolve()),"OUTPUT_OUTSIDE_Q")
    need(not output.exists() and not output.is_symlink(),"OUTPUT_EXISTS")
    previous=validate_previous(root)
    freeze_ref,freeze_raw=ref(root,"evidence/source/freeze.json",32*1024*1024)
    build_ref,build_raw=ref(root,"evidence/build/manifest.json",2*1024*1024)
    current=validate_current(root,freeze_raw,build_raw,previous["prior_rows"])
    target_rows=json.loads(freeze_raw)["artifacts"]
    composite={r["path"]:{"bytes":r["bytes"],"sha256":r["sha256"]} for r in target_rows}
    need(len(composite)==len(target_rows)==46001,"TARGET_SOURCE_DUPLICATE_OR_COUNT")
    composite_rows=[{"path":p,**composite[p]} for p in sorted(composite)]
    need(composite=={r["path"]:{"bytes":r["bytes"],"sha256":r["sha256"]} for r in target_rows},"COMPOSITE_ROWS")
    payload=[];overlay=[]
    source_by_path={r["path"]:r for r in target_rows}
    for rel in current["changed_paths"]:
        raw=read_regular(root,rel,4*1024*1024);row=source_by_path[rel]
        need(row["bytes"]==len(raw) and row["sha256"]==sha(raw),"OVERLAY_SOURCE:"+rel)
        mode=stat.S_IMODE((root/rel).stat().st_mode);member="source-delta/"+rel
        overlay.append({"path":rel,"archive_member":member,"bytes":len(raw),"sha256":sha(raw),"mode":mode})
        payload.append((member,raw,mode))
    controls=[("controls/evidence/source/freeze.json",freeze_raw,0o644),
              ("controls/evidence/build/manifest.json",build_raw,0o644)]
    proofrefs=[previous["closure_ref"],previous["outer_manifest"],previous["outer_local_audit"],
               previous["outer_archive"],previous["v2_manifest"],previous["v2_packet"],
               previous["base_refs"]["base_descriptor"],previous["base_refs"]["base_remote_proof"],
               *previous["v1_refs"].values(),*current["proof_refs"]]
    unique={}
    for row in proofrefs:
        prior=unique.get(row["path"])
        need(prior is None or prior==row,"PROOF_REF_CONFLICT:"+row["path"])
        unique[row["path"]]=row
    for p,rr in list(unique.items()):
        raw=read_regular(root,p,32*1024*1024)
        need(len(raw)==rr["bytes"] and sha(raw)==rr["sha256"],"PROOF_REF:"+p)
        # Prior archive bodies remain in the verified remote parent closure.
        # Keep their exact references without duplicating them in each successor.
        if p.endswith(".tar.gz"):
            continue
        mode=stat.S_IMODE((root/p).stat().st_mode);member="proofs/"+p
        controls.append((member,raw,mode))
    raw_total=sum(len(raw) for _,raw,_ in payload+controls)
    need(raw_total<=64*1024*1024,"RAW_PACKET_CAP")
    output.mkdir(parents=True)
    packet_path=output/"source-delta-v3.tar.gz"
    with packet_path.open("xb") as f:
        with gzip.GzipFile(filename="",mode="wb",fileobj=f,mtime=0) as gz:
            with tarfile.open(fileobj=gz,mode="w") as tf:
                for name,raw,mode in payload+controls:add_tar(tf,name,raw,mode)
    packet_raw=packet_path.read_bytes();need(len(packet_raw)<=32*1024*1024,"COMPRESSED_PACKET_CAP")
    member_rows=overlay+[{"path":"evidence/source/freeze.json","archive_member":"controls/evidence/source/freeze.json","bytes":len(freeze_raw),"sha256":sha(freeze_raw),"mode":0o644},
                         {"path":"evidence/build/manifest.json","archive_member":"controls/evidence/build/manifest.json","bytes":len(build_raw),"sha256":sha(build_raw),"mode":0o644}]
    proof_rows=[]
    for member,raw,mode in controls[2:]:
        proof_rows.append({"archive_member":member,"bytes":len(raw),"sha256":sha(raw),"mode":mode})
    manifest={"schema":"source-control-composite-delta-manifest-v3",
      "status":"LOCAL_SOURCE16_COMPOSITE_VERIFIED_PENDING_REMOTE_FULL_GET",
      "prior_composite":{"source_freeze_sha256":OLD_FREEZE,"build_manifest_sha256":OLD_BUILD,
         "closure_ref":previous["closure_ref"],"remote_packet_full_get_reused":True},
      "base":{"source_freeze_sha256":BASE_FREEZE,"build_manifest_sha256":BASE_BUILD,
         "base_remote_full_get_reused":True,"base_proof_ref":previous["base_refs"]["base_remote_proof"]},
      "successor":{"source_freeze_ref":freeze_ref,"build_manifest_ref":build_ref,
         "source_member_count":len(composite_rows),"composite_rows_sha256":canonical_sha(composite_rows)},
      "changed_paths":current["changed_paths"],"added_paths":[],"removed_paths":[],
      "overlay_source_body_count":len(overlay),"overlay_members":overlay,"proof_members":proof_rows,
      "proof_refs":list(unique.values()),"member_count":len(member_rows)+len(proof_rows),
      "raw_bytes":raw_total,"packet":{"path":packet_path.name,"bytes":len(packet_raw),"sha256":sha(packet_raw)},
      "native_recompiled":False,"campaign_admission":False,"deployment_authorized":False,"lambda_invoked":False}
    mr=(json.dumps(manifest,sort_keys=True,indent=2)+"\n").encode();(output/"manifest-v3.json").write_bytes(mr)
    audits=[]
    rows={n:(raw,mode)for n,raw,mode in payload+controls}
    with tarfile.open(packet_path,"r:gz") as tf:
        infos=tf.getmembers();need(len(infos)==len(rows) and {i.name for i in infos}==set(rows),"LOCAL_TAR_PATHSET")
        for i in infos:
            expected,mode=rows[i.name];body=tf.extractfile(i).read(len(expected)+1)
            need(i.isfile()and not i.issym()and not i.islnk()and len(body)==len(expected)
                 and sha(body)==sha(expected)and i.mode==mode,"LOCAL_TAR_MEMBER:"+i.name)
            audits.append({"path":i.name,"bytes":len(body),"mode":i.mode,"sha256":sha(body)})
    local={"schema":"source-control-composite-delta-local-v3","status":"LOCAL_PACKET_AND_SOURCE16_MAP_VERIFIED_PRIOR_FULL_GET_NOT_REPEATED",
      "manifest_sha256":sha(mr),"packet_sha256":sha(packet_raw),"member_count":len(audits),"members":audits,
      "source_member_count":len(composite_rows),"composite_rows_sha256":canonical_sha(composite_rows),
      "prior_composite_closure_sha256":previous["closure_ref"]["sha256"],
      "base_full_get_repeated":False,"campaign_admission":False,"lambda_invoked":False}
    lr=(json.dumps(local,sort_keys=True,indent=2)+"\n").encode();(output/"local-verification-v3.json").write_bytes(lr)
    desc={"schema":"source-control-composite-delta-descriptor-v3","status":"LOCAL_SOURCE16_PACKET_VERIFIED_PENDING_REMOTE_FULL_GET",
      "manifest":{"path":"manifest-v3.json","bytes":len(mr),"sha256":sha(mr)},
      "packet":{"path":packet_path.name,"bytes":len(packet_raw),"sha256":sha(packet_raw)},
      "local_verification":{"path":"local-verification-v3.json","bytes":len(lr),"sha256":sha(lr)},
      "source_freeze_sha256":TARGET_FREEZE,"build_manifest_sha256":TARGET_BUILD,
      "source_member_count":len(composite_rows),"overlay_body_count":len(overlay),"raw_bytes":raw_total,
      "native_recompiled":False,"campaign_admission":False,"deployment_authorized":False,"lambda_invoked":False}
    dr=(json.dumps(desc,sort_keys=True,indent=2)+"\n").encode();(output/"descriptor-v3.json").write_bytes(dr)
    return {"status":desc["status"],"descriptor_sha256":sha(dr),"packet_sha256":sha(packet_raw),
      "packet_bytes":len(packet_raw),"manifest_sha256":sha(mr),"member_count":len(audits),
      "source_member_count":len(composite_rows),"overlay_body_count":len(overlay),
      "changed_paths":current["changed_paths"],"previous_closure":previous["closure_ref"]}
def main():
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,default=ROOT);p.add_argument("--output",type=Path,default=Path("Q/source-delta-archive-v3/package-v1"));a=p.parse_args()
    print(json.dumps(materialize(a.root,a.output),sort_keys=True))
if __name__=="__main__":main()
