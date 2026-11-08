#!/usr/bin/env python3
"""Root-reviewed, exact two-file auxiliary-role install; not executed here.

Default mode is read-only preflight. --execute requires a root review and a
fresh action-bound current-pair GetFunctionConfiguration proof. No gate,
deployment, invoke, AWS, native, source, or reserve operation is performed.
"""
import argparse, hashlib, importlib, json, os, shutil, sys, time, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
Q = ROOT / "Q/current-auxiliary-role-pair-install-v1"
W_TARGET = "evidence/qualification/output-only-deployment-v2/output-role.json"
T_TARGET = "evidence/qualification/auxiliary-controller-integration-v1/auxiliary-t-role.json"
W_CAND = "Q/current-output-role-portable-manifest-v2/output-role.json"
T_CAND = "Q/current-t-role-evidence-ref-refresh-v1/prepared-r1/auxiliary-t-role.json"
W_SHA = "c98da22fb49ff54e8514aa646c838b079e8e161f64a07ac1566bbf5b92df0c35"
T_SHA = "cb685465bce5f3c217f284ae10f60312c508d5a199be938d9615f08baedb63e9"
OLD_W_SHA = "ca14bfb1e9a51d712b51561528efef8d826d05e7d20d7cfb25b9b471300a36ae"
FREEZE_SHA = "7f4e1ae2b2f8b6ebb4f97dbb5b17c6417248f411055da52c6b43cf66363c7dc1"
BUILD_SHA = "20d07d1449d41ffc8207c448fe28552d67257c7de6603424cbdce6ed96bb1811"
RUNTIME_SOURCE = "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
RUNTIME_BUILD = "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
RUNTIME_INDEX_SHA = "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee"
W_INDEX_SHA = "766ca5c6dc031ec60714aa9896e7d23fa78617f0b8f05b23307a0e5c4ab6957e"
MODULE_SHAS = {
    "campaign":"c064fee7ee753365dc70942e4bc793ca3a07983e0a97d3595fb22bd1ab5ae3b4",
    "controller":"b1660d9a30ca31e88909523022a92406ff8de595dc9b64ede46a104d1f2067bc",
    "deployment_generation":"7c5695faa4c649b239d8f95dd6a869dc02f257842f030413008b30e203ab6871",
    "worker_roles":"b0637306574b442bee352dfb2eb3931a744e1b36dc74ec118bdb2c2919dc8ec5",
    "auxiliary_roles":"27eabfa090526252abe331cc1768443cb4bcfb8cf9d1dd4541aef2354466939d",
    "t_witness":"a38ed0f39bf26e3a8249108279584cef7a5b87158bff0057a43fe8827d6c2d61",
    "actions":"6bdaad17db405d4195b3b068fd8e8de2f2d855501f75f0c19a800f224408a575",
}
READBACK_PRODUCER = "Q/current-auxiliary-role-pair-install-v1/read_current_pair_config_v1.py"

def digest_bytes(b): return hashlib.sha256(b).hexdigest()
def digest(path): return digest_bytes(Path(path).read_bytes())
def need(ok, why):
    if not ok: raise ValueError(why)
def ref(path):
    path = str(path)
    p = ROOT / path
    need(not p.is_symlink() and p.is_file(), "REF_MISSING_OR_SYMLINK:"+path)
    b = p.read_bytes()
    return {"path":path,"sha256":digest_bytes(b),"bytes":len(b)}
def fsync_dir(path):
    fd=os.open(path,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)
def write_new(path, data):
    path=Path(path); fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"wb") as f: f.write(data); f.flush(); os.fsync(f.fileno())
    fsync_dir(path.parent)
def jbytes(obj): return (json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
def safe_target(rel, allow_absent=False):
    path=Path(rel); need(not path.is_absolute() and ".." not in path.parts, "TARGET_PATH_INVALID")
    p=ROOT
    for part in path.parts:
        p=p/part; need(not p.is_symlink(),"TARGET_SYMLINK:"+rel)
    need(p.is_file() or allow_absent and not p.exists(),"TARGET_NOT_REGULAR_OR_ABSENT:"+rel)
    return p
def snapshot_module_sources(mods):
    freeze=json.loads((ROOT/"evidence/source/freeze.json").read_bytes())
    rows={r.get("path"):r.get("sha256") for r in freeze.get("artifacts",[]) if isinstance(r,dict)}
    need(digest(ROOT/"evidence/source/freeze.json")==FREEZE_SHA,"ACTIVE_FREEZE_DRIFT")
    need(digest(ROOT/"evidence/build/manifest.json")==BUILD_SHA,"ACTIVE_BUILD_DRIFT")
    for name, expected in MODULE_SHAS.items():
        m=mods[name]; path=Path(m.__file__).resolve()
        need(path==ROOT/"python"/(name+".py"),"ACTIVE_MODULE_ORIGIN:"+name)
        need(digest(path)==expected and rows.get("python/"+name+".py")==expected,"ACTIVE_MODULE_PIN:"+name)
    return {n:ref("python/"+n+".py") for n in MODULE_SHAS}
def load_pair():
    sys.path.insert(0,str(ROOT/"python"))
    mods={n:importlib.import_module(n) for n in (*MODULE_SHAS,"actions")}
    module_refs=snapshot_module_sources(mods)
    cfg=mods["campaign"].configuration(ROOT)
    worker=mods["controller"].build_artifact_path(ROOT,"worker_package_path","worker.zip")
    layer=mods["controller"].build_artifact_path(ROOT,"telemetry_layer_path","telemetry-layer.zip")
    generation,bridge=mods["controller"].resolve_operation_generation(ROOT,cfg,worker,layer,purpose="auxiliary")
    idx=mods["deployment_generation"].load_generation_index(generation,cfg)
    identity={"source_freeze_sha256":generation.source_freeze_sha256,
      "build_manifest_sha256":generation.build_manifest_sha256,
      "worker_package_sha256":generation.worker_package_sha256,
      "telemetry_layer_sha256":generation.telemetry_layer_sha256,
      "telemetry_layer_arn":(idx.get("telemetry_layer") or {}).get("arn")}
    need(identity.get("source_freeze_sha256")==RUNTIME_SOURCE and identity.get("build_manifest_sha256")==RUNTIME_BUILD,"RUNTIME99_IDENTITY_DRIFT")
    index_ref=ref("evidence/deployment/generations/"+RUNTIME_SOURCE+"/"+RUNTIME_BUILD+"/index.json")
    need(index_ref["sha256"]==RUNTIME_INDEX_SHA,"RUNTIME99_INDEX_DRIFT")
    need(isinstance(bridge,dict) and bridge.get("status")=="RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_VERIFIED","RUNTIME99_BRIDGE_REQUIRED")
    wref=ref(W_CAND);tref=ref(T_CAND)
    need(wref["sha256"]==W_SHA and tref["sha256"]==T_SHA,"CANDIDATE_SHA_DRIFT")
    out=mods["worker_roles"].load_output_role(ROOT,cfg,Path(W_CAND),main_identity=identity)
    workloads=json.loads((ROOT/"config/workloads.json").read_bytes())
    t=mods["auxiliary_roles"].load_t_role(ROOT,{"path":T_CAND,"sha256":T_SHA},workloads,identity,out)
    need(out["manifest_sha256"]==W_SHA and len(t["cells"])==112,"PAIR_LOADER_RESULT")
    need(out["manifest"].get("index_sha256")==W_INDEX_SHA,"W_INDEX_BINDING_DRIFT")
    need(t["manifest"].get("output_role_manifest_sha256")==W_SHA,"T_TO_W_BINDING_DRIFT")
    functions=[]
    for memory,row in sorted(out["functions"].items()):
        functions.append({"memory_mb":memory,"function_name":row["function_name"],"version":row["version"]})
    return mods,cfg,identity,bridge,out,t,module_refs,index_ref,functions
def verify_readback(proof_ref, out, identity, functions, mods):
    proof=json.loads((ROOT/proof_ref["path"]).read_bytes())
    need(ref(proof_ref["path"])==proof_ref,"READBACK_PROOF_DRIFT")
    need(proof.get("status")=="ACTUAL_QUALIFIED_OUTPUT_CONFIG_READBACKS_V2","FRESH_READBACK_REQUIRED")
    need(proof.get("pair_refs")==[{"path":W_CAND,"sha256":W_SHA},{"path":T_CAND,"sha256":T_SHA}],"READBACK_PAIR_BINDING")
    need(proof.get("parent_identity")==identity and proof.get("functions")==functions,"READBACK_CURRENT_CONTEXT")
    producer=ref(READBACK_PRODUCER); need(proof.get("producer_ref")==producer,"READBACK_PRODUCER_DRIFT")
    context=proof.get("context_refs",[]); need(isinstance(context,list) and context,"READBACK_CONTEXT_MISSING")
    for r in context: need(ref(r["path"])==r,"READBACK_CONTEXT_REF_DRIFT")
    context_paths={r["path"] for r in context}
    required={W_CAND,T_CAND,"Q/current-t-role-evidence-ref-refresh-v1/prepared-r1/qualification.json",
      "Q/current-auxiliary-role-materializer-v1/finalized/current-output-role-v1/isolated-root/evidence/qualification/current-output-role/output-deployment-index.json",
      "evidence/source/freeze.json","evidence/build/manifest.json","config/campaign.json","config/workloads.json",
      "evidence/deployment/generations/"+RUNTIME_SOURCE+"/"+RUNTIME_BUILD+"/index.json"}
    required.update("python/"+name+".py" for name in MODULE_SHAS)
    need(required<=context_paths,"READBACK_CONTEXT_INCOMPLETE")
    # Require successful action evidence, exact qualified names/versions, and active SDK checks.
    term=proof.get("action_terminal_ref",{}); terminal=json.loads((ROOT/term["path"]).read_bytes())
    need(ref(term["path"])==term and terminal.get("schema_version")==3 and terminal.get("status")=="SUCCEEDED" and terminal.get("operation")=="auxiliary-qualified-config-readbacks-v2","READBACK_ACTION_NOT_SUCCEEDED")
    action_dir=Path(term["path"]).parent; need(action_dir.parent==Path("evidence/actions") and len(action_dir.name)==32 and terminal.get("action_id")==action_dir.name,"READBACK_ACTION_NAMESPACE")
    started_ref=ref((action_dir/"started.json").as_posix()); started=json.loads((ROOT/started_ref["path"]).read_bytes())
    need(started.get("action_id")==action_dir.name and started.get("operation")==terminal["operation"] and started.get("status")=="STARTED","READBACK_STARTED_REF")
    need(terminal.get("argv")==[str(ROOT/READBACK_PRODUCER),"--root",str(ROOT),"--execute-readback"] and started.get("argv")==terminal["argv"],"READBACK_COMMAND_BINDING")
    expected_inputs={str(ROOT/r["path"]):r["sha256"] for r in context+[producer]}
    for record in (started,terminal):
        need({r["path"]:r["sha256"] for r in record.get("inputs",[])}==expected_inputs,"READBACK_ACTION_INPUTS")
    outputs={r["path"]:r["sha256"] for r in terminal.get("outputs",[])}
    qref=proof.get("qualification_ref",{}); need(outputs.get(qref["path"])==qref["sha256"],"READBACK_QUALIFICATION_ACTION_OUTPUT")
    q=json.loads((ROOT/qref["path"]).read_bytes()); need(q.get("schema")=="current-auxiliary-role-config-readback-qualification-v1" and q.get("pair_refs")==proof["pair_refs"] and q.get("parent_identity")==identity and q.get("context_refs")==context and q.get("strict_T_cells")==112,"READBACK_QUALIFICATION_BINDING")
    need(terminal.get("exit_code")==0,"READBACK_ACTION_EXIT")
    rows=proof.get("rows",[]); need(len(rows)==2 and {r.get("memory_mb") for r in rows}=={1769,10240},"READBACK_MEMORY_COVERAGE")
    for row in rows:
        memory=row["memory_mb"]; deployment=out["functions"][memory]
        req=row["request"]; expected={"operation":"GetFunctionConfiguration","account":out["manifest"]["account"],"region":out["manifest"]["region"],"FunctionName":deployment["function_name"],"Qualifier":deployment["version"]}
        need(req==expected,"READBACK_REQUEST_IDENTITY")
        reqref=row["request_started_ref"]; rspref=row["response_ref"]
        need(outputs.get(reqref["path"])==reqref["sha256"] and outputs.get(rspref["path"])==rspref["sha256"],"READBACK_RESPONSE_ACTION_OUTPUT")
        request_doc=json.loads((ROOT/reqref["path"]).read_bytes());need(ref(reqref["path"])==reqref and request_doc.get("request")==expected,"READBACK_REQUEST_RECEIPT")
        rsp=json.loads((ROOT/rspref["path"]).read_bytes());need(ref(rspref["path"])==rspref,"READBACK_RESPONSE_DRIFT")
        mods["worker_roles"].verify_output_runtime_configuration(rsp,{"role":"output","deployment":deployment,"package_sha256":out["manifest"]["package_sha256"]})
    return proof
def unresolved_intent():
    for p in Q.glob("runs/*/intent.json"):
        term=p.parent/"terminal.json"
        if not term.exists(): return p
    return None
def preflight():
    mods,cfg,identity,bridge,out,t,module_refs,index_ref,functions=load_pair()
    w=safe_target(W_TARGET); tpath=safe_target(T_TARGET,allow_absent=True)
    before=ref(W_TARGET); need(before["sha256"]==OLD_W_SHA,"PENDING_W_BEFOREIMAGE_DRIFT")
    need(not tpath.exists(),"T_TARGET_NOT_ABSENT")
    blocked=unresolved_intent(); need(blocked is None,"INCOMPLETE_PRIOR_TRANSACTION:"+str(blocked))
    return {"schema":"current-auxiliary-role-pair-install-plan-v1","status":"READY_FOR_ROOT_REVIEW_PENDING_FRESH_READBACK",
      "authority":{"AWS":False,"Lambda":False,"canonical_role_write":False,"gate_write":False,"native_write":False,"reserve":False,"source_write":False},
      "targets":[{"path":W_TARGET,"before":before,"after":{"path":W_CAND,"sha256":W_SHA}},
                  {"path":T_TARGET,"before":"ABSENT","after":{"path":T_CAND,"sha256":T_SHA}}],
      "runtime":{"bridge_status":bridge["status"],"identity":identity,"runtime_index_ref":index_ref,
                  "active_module_refs":module_refs},"active_pair_loaders":{"W":"PASS","T":"PASS","T_cells":len(t["cells"])},
      "published_functions":functions,
      "readback":{"required_before_apply":True,"current_pair_action_bound_proof_available":False,
         "producer":ref(READBACK_PRODUCER),
         "limitation":"Fresh two-function configuration proof must be produced after root review and when the campaign lock is free; this plan contains no AWS readback."},
      "post_install":{"ordinary_command":"python3 python/campaign.py --root <capture-root> qualification --auxiliary-role-manifest "+T_TARGET,
         "gate_write_by_installer":False,"campaign_admission":False}}
def apply(review_path, readback_path):
    from contextlib import nullcontext
    mods,cfg,identity,bridge,out,t,module_refs,index_ref,functions=load_pair()
    plan=preflight(); planhash=digest_bytes(jbytes(plan))
    review=json.loads(Path(review_path).read_bytes())
    need(review.get("status")=="ROOT_APPROVED_EXACT_CURRENT_AUXILIARY_ROLE_PAIR_INSTALL" and review.get("plan_sha256")==planhash and review.get("tool_sha256")==digest(__file__),"ROOT_REVIEW_REQUIRED")
    readback_ref=ref(readback_path); proof=verify_readback(readback_ref,out,identity,functions,mods)
    with mods["actions"].campaign_lock(ROOT):
        # Repeat identity, loader, beforeimage, absence and readback checks under the campaign lock.
        locked=preflight(); need(digest_bytes(jbytes(locked))==planhash,"LOCKED_PLAN_DRIFT")
        verify_readback(readback_ref,out,identity,functions,mods)
        run=Q/"runs"/(str(time.time_ns())+"-"+uuid.uuid4().hex[:8]); run.mkdir(parents=True,mode=0o700,exist_ok=False)
        write_new(run/"STARTED.json",jbytes({"schema":"current-auxiliary-role-pair-install-started-v1","status":"STARTED","plan_sha256":planhash,"W_sha256":W_SHA,"T_sha256":T_SHA,"campaign_lock":"HELD","authority":{"AWS":False,"Lambda":False,"gate_write":False,"source_write":False,"native_write":False,"reserve":False}}))
        wdst=safe_target(W_TARGET); tdst=safe_target(T_TARGET,allow_absent=True)
        backup=run/"beforeimage-pending-w.json"
        staged=[]
        try:
            write_new(backup,wdst.read_bytes())
            need(digest(backup)==OLD_W_SHA,"BEFOREIMAGE_ARCHIVE_MISMATCH")
            intent={"schema":"current-auxiliary-role-pair-install-intent-v1","status":"STARTED",
              "plan_sha256":planhash,"review_ref":ref(str(Path(review_path).relative_to(ROOT))),"readback_ref":readback_ref,
              "beforeimage_ref":{"path":backup.relative_to(ROOT).as_posix(),"sha256":digest(backup)},
              "targets":[W_TARGET,T_TARGET],"new_refs":[{"path":W_CAND,"sha256":W_SHA},{"path":T_CAND,"sha256":T_SHA}],
              "note":"Two per-file replacements are journaled; this is not a two-file atomic transaction."}
            write_new(run/"intent.json",jbytes(intent))
            for target,source,expected in ((W_TARGET,W_CAND,W_SHA),(T_TARGET,T_CAND,T_SHA)):
                dest=safe_target(target,allow_absent=(target==T_TARGET)); temp=dest.with_name("."+dest.name+".pair-"+uuid.uuid4().hex+".tmp")
                write_new(temp,(ROOT/source).read_bytes()); need(digest(temp)==expected,"STAGED_CANDIDATE_SHA")
                staged.append((dest,temp,target))
            replaced=[]
            for dest,temp,target in staged:
                if target==W_TARGET: need(digest(dest)==OLD_W_SHA,"W_BEFOREIMAGE_DRIFT_UNDER_LOCK")
                else: need(not dest.exists(),"T_TARGET_APPEARED_UNDER_LOCK")
                os.replace(temp,dest); fsync_dir(dest.parent); replaced.append(target)
                write_new(run/("progress-"+str(len(replaced))+".json"),jbytes({"replaced":replaced,"target":target}))
            # Strictly reload exactly the installed fixed files. No gate lookup or invocation.
            current_w=mods["worker_roles"].load_output_role(ROOT,cfg,Path(W_TARGET),main_identity=identity)
            workloads=json.loads((ROOT/"config/workloads.json").read_bytes())
            current_t=mods["auxiliary_roles"].load_t_role(ROOT,{"path":T_TARGET,"sha256":T_SHA},workloads,identity,current_w)
            need(current_w["manifest_sha256"]==W_SHA and len(current_t["cells"])==112,"POST_INSTALL_ACTIVE_LOADER")
            write_new(run/"terminal.json",jbytes({"schema":"current-auxiliary-role-pair-install-terminal-v1","status":"SUCCEEDED","W_sha256":W_SHA,"T_sha256":T_SHA,"active_W_loader":"PASS","active_T_loader":"PASS","gate_write":False,"campaign_admission":False,"invocations":0}))
        except Exception as exc:
            # Preserve all inputs and receipts. Restore W if replaced; move a newly installed T back to recovery.
            errors=[]
            try:
                if tdst.exists() and digest(tdst)==T_SHA:
                    recovery=run/"recovered-new-t-role.json"; os.replace(tdst,recovery); fsync_dir(tdst.parent)
                if backup.is_file() and digest(backup)==OLD_W_SHA and wdst.is_file() and digest(wdst)==W_SHA:
                    restore=wdst.with_name("."+wdst.name+".restore-"+uuid.uuid4().hex+".tmp")
                    write_new(restore,backup.read_bytes()); os.replace(restore,wdst); fsync_dir(wdst.parent)
                need(digest(wdst)==OLD_W_SHA and not tdst.exists(),"ROLLBACK_VERIFICATION_FAILED")
            except Exception as rollback: errors.append(type(rollback).__name__+":"+str(rollback))
            write_new(run/"error.json",jbytes({"status":"FAILED","error":type(exc).__name__+":"+str(exc),"rollback_errors":errors}))
            write_new(run/"terminal.json",jbytes({"schema":"current-auxiliary-role-pair-install-terminal-v1","status":"FAILED","reason":type(exc).__name__+":"+str(exc),"rollback_errors":errors,"automatic_retry":False}))
            raise
    print(json.dumps({"run":str(run),"status":"SUCCEEDED","W_sha256":W_SHA,"T_sha256":T_SHA},sort_keys=True))

if __name__=="__main__":
    ap=argparse.ArgumentParser(); ap.add_argument("--execute",action="store_true"); ap.add_argument("--review",type=Path); ap.add_argument("--readback-proof",type=Path)
    args=ap.parse_args()
    if not args.execute:
        print(json.dumps(preflight(),sort_keys=True,indent=2))
    else:
        need(args.review is not None and args.readback_proof is not None,"REVIEW_AND_FRESH_READBACK_REQUIRED")
        apply(args.review,args.readback_proof)
