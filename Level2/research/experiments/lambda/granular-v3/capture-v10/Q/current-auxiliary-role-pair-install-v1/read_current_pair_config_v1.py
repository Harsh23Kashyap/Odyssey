#!/usr/bin/env python3
"""Prepare fresh action-bound W function configuration readbacks for exact pair.

Source-only preparation. Running with --execute-readback performs exactly two
GetFunctionConfiguration reads, no Lambda invocation and no deployment change.
Do not execute before independent root review and collector lock-free status.
"""
import argparse, hashlib, importlib, json, os, sys, time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
W="Q/current-output-role-portable-manifest-v2/output-role.json"
T="Q/current-t-role-evidence-ref-refresh-v1/prepared-r1/auxiliary-t-role.json"
W_SHA="c98da22fb49ff54e8514aa646c838b079e8e161f64a07ac1566bbf5b92df0c35"
T_SHA="cb685465bce5f3c217f284ae10f60312c508d5a199be938d9615f08baedb63e9"
RUNTIME_SOURCE="99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
RUNTIME_BUILD="2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
INDEX_SHA="ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee"
FREEZE_SHA="7f4e1ae2b2f8b6ebb4f97dbb5b17c6417248f411055da52c6b43cf66363c7dc1"
BUILD_SHA="20d07d1449d41ffc8207c448fe28552d67257c7de6603424cbdce6ed96bb1811"
MODULES={"campaign":"c064fee7ee753365dc70942e4bc793ca3a07983e0a97d3595fb22bd1ab5ae3b4",
"controller":"b1660d9a30ca31e88909523022a92406ff8de595dc9b64ede46a104d1f2067bc",
"deployment_generation":"7c5695faa4c649b239d8f95dd6a869dc02f257842f030413008b30e203ab6871",
"worker_roles":"b0637306574b442bee352dfb2eb3931a744e1b36dc74ec118bdb2c2919dc8ec5",
"auxiliary_roles":"27eabfa090526252abe331cc1768443cb4bcfb8cf9d1dd4541aef2354466939d",
"t_witness":"a38ed0f39bf26e3a8249108279584cef7a5b87158bff0057a43fe8827d6c2d61"}
MODULES["actions"]="6bdaad17db405d4195b3b068fd8e8de2f2d855501f75f0c19a800f224408a575"
W_INDEX="Q/current-auxiliary-role-materializer-v1/finalized/current-output-role-v1/isolated-root/evidence/qualification/current-output-role/output-deployment-index.json"
W_INDEX_SHA="766ca5c6dc031ec60714aa9896e7d23fa78617f0b8f05b23307a0e5c4ab6957e"

def need(v,c):
    if not v: raise ValueError(c)
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def ref(root,rel):
    p=root/rel
    need(not p.is_symlink() and p.is_file(),"REF_MISSING_OR_SYMLINK:"+rel)
    b=p.read_bytes(); return {"path":rel,"bytes":len(b),"sha256":hashlib.sha256(b).hexdigest()}
def jbytes(o): return (json.dumps(o,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
def load_current(root):
    sys.path.insert(0,str(root/"python")); mods={n:importlib.import_module(n) for n in MODULES}
    freeze=json.loads((root/"evidence/source/freeze.json").read_bytes())
    frozen={r.get("path"):r.get("sha256") for r in freeze.get("artifacts",[]) if isinstance(r,dict)}
    need(sha(root/"evidence/source/freeze.json")==FREEZE_SHA and sha(root/"evidence/build/manifest.json")==BUILD_SHA,"ACTIVE_SOURCE_BUILD_DRIFT")
    module_refs=[]
    for n,expected in MODULES.items():
        p=Path(mods[n].__file__).resolve(); need(p==root/"python"/(n+".py") and sha(p)==expected and frozen.get("python/"+n+".py")==expected,"ACTIVE_MODULE_DRIFT:"+n)
        module_refs.append(ref(root,"python/"+n+".py"))
    cfg=mods["campaign"].configuration(root)
    worker=mods["controller"].build_artifact_path(root,"worker_package_path","worker.zip")
    layer=mods["controller"].build_artifact_path(root,"telemetry_layer_path","telemetry-layer.zip")
    generation,bridge=mods["controller"].resolve_operation_generation(root,cfg,worker,layer,purpose="auxiliary")
    index=mods["deployment_generation"].load_generation_index(generation,cfg)
    identity={"source_freeze_sha256":generation.source_freeze_sha256,"build_manifest_sha256":generation.build_manifest_sha256,
      "worker_package_sha256":generation.worker_package_sha256,"telemetry_layer_sha256":generation.telemetry_layer_sha256,
      "telemetry_layer_arn":(index.get("telemetry_layer") or {}).get("arn")}
    need(identity["source_freeze_sha256"]==RUNTIME_SOURCE and identity["build_manifest_sha256"]==RUNTIME_BUILD,"RUNTIME_IDENTITY_DRIFT")
    indexref=ref(root,"evidence/deployment/generations/"+RUNTIME_SOURCE+"/"+RUNTIME_BUILD+"/index.json")
    need(indexref["sha256"]==INDEX_SHA and bridge.get("status")=="RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_VERIFIED","RUNTIME_BRIDGE_OR_INDEX_DRIFT")
    wr=ref(root,W); tr=ref(root,T); need(wr["sha256"]==W_SHA and tr["sha256"]==T_SHA,"ROLE_PAIR_DRIFT")
    output=mods["worker_roles"].load_output_role(root,cfg,Path(W),main_identity=identity)
    need(ref(root,W_INDEX)["sha256"]==W_INDEX_SHA and output["manifest"].get("index_sha256")==W_INDEX_SHA,"W_OUTPUT_INDEX_DRIFT")
    workloads=json.loads((root/"config/workloads.json").read_bytes())
    trole=mods["auxiliary_roles"].load_t_role(root,{"path":T,"sha256":T_SHA},workloads,identity,output)
    need(len(trole["cells"])==112 and trole["manifest"]["output_role_manifest_sha256"]==W_SHA,"T_CANDIDATE_NOT_STRICT")
    functions=[]
    for memory,row in sorted(output["functions"].items()): functions.append({"memory_mb":memory,"function_name":row["function_name"],"version":row["version"]})
    # Bind all evidence bytes read by the strict loaders into the readback action context.
    paths={"evidence/source/freeze.json","evidence/build/manifest.json","config/campaign.json","config/workloads.json",W,T,
      "Q/current-t-role-evidence-ref-refresh-v1/prepared-r1/qualification.json",
      W_INDEX}
    q=json.loads((root/"Q/current-t-role-evidence-ref-refresh-v1/prepared-r1/qualification.json").read_bytes())
    paths.update(r["path"] for r in q.get("evidence",[]) if isinstance(r,dict) and isinstance(r.get("path"),str))
    paths.update(r["path"] for r in trole["witness_refs"] if isinstance(r,dict))
    paths.update("python/"+n+".py" for n in MODULES)
    paths.add(indexref["path"])
    for row in trole["cells"].values(): paths.add(row["preinvoke_plan"]["path"]); paths.add(row["reference"]["path"])
    for key in ("source_freeze","build_manifest","build_recipe","package","catalog","fixture_catalog","index","qualification_receipt"):
        paths.add(output["manifest"][key+"_path"])
    context=[ref(root,p) for p in sorted(paths)]
    return mods,identity,bridge,indexref,output,trole,functions,module_refs,context

def produce(root):
    root=Path(root).resolve(); producer_path=Path(__file__).resolve().relative_to(root).as_posix()
    sys.path.insert(0,str(root/"python")); actions=importlib.import_module("actions")
    need(Path(actions.__file__).resolve()==root/"python/actions.py" and sha(actions.__file__)==MODULES["actions"],"ACTIONS_MODULE_ORIGIN_OR_SHA")
    atomic_create_json, campaign_lock, run_action=actions.atomic_create_json,actions.campaign_lock,actions.run_action
    with campaign_lock(root):
        mods,identity,bridge,indexref,output,trole,functions,module_refs,context=load_current(root)
        producer=ref(root,producer_path); pair=[{"path":W,"sha256":W_SHA},{"path":T,"sha256":T_SHA}]
        action_id_holder={}; rows=[]
        inputs=[root/r["path"] for r in context]+[root/producer_path]
        def callback(directory):
            qualification={"schema":"current-auxiliary-role-config-readback-qualification-v1","pair_refs":pair,
              "parent_identity":identity,"functions":functions,"runtime_index_ref":indexref,
              "runtime_bridge_status":bridge["status"],"active_module_refs":module_refs,"context_refs":context,
              "readback_producer_ref":producer,"completed_utc_ns":time.time_ns(),"strict_W_cells":len(output["catalog"]),
              "strict_T_cells":len(trole["cells"]),"campaign_admission":False}
            qpath=directory/"strict-current-pair-qualification.json"; atomic_create_json(qpath,qualification); artifacts=[qpath]
            import boto3
            client=boto3.Session(profile_name="edinburgh-shyam",region_name="us-west-1").client("lambda")
            for memory in (1769,10240):
                deployment=output["functions"][memory]
                request={"operation":"GetFunctionConfiguration","account":output["manifest"]["account"],
                  "region":output["manifest"]["region"],"FunctionName":deployment["function_name"],"Qualifier":deployment["version"]}
                reqpath=directory/("request-"+str(memory)+".json")
                atomic_create_json(reqpath,{"request":request,"started_utc_ns":time.time_ns()})
                actual=client.get_function_configuration(FunctionName=request["FunctionName"],Qualifier=request["Qualifier"])
                rsppath=directory/("response-"+str(memory)+".json"); atomic_create_json(rsppath,actual)
                mods["worker_roles"].verify_output_runtime_configuration(actual,{"role":"output","deployment":deployment,
                  "package_sha256":output["manifest"]["package_sha256"]})
                expected_arn=f"arn:aws:lambda:{request['region']}:{request['account']}:function:{request['FunctionName']}:{request['Qualifier']}"
                need(actual.get("FunctionArn")==expected_arn and actual.get("FunctionName")==request["FunctionName"] and actual.get("Version")==request["Qualifier"],"READBACK_EXACT_QUALIFIED_ARN")
                metadata=actual.get("ResponseMetadata",{}); need(metadata.get("HTTPStatusCode")==200 and bool(metadata.get("RequestId")),"READBACK_RESPONSE_METADATA")
                rows.append({"memory_mb":memory,"request":request,
                  "request_started_ref":ref(root,reqpath.relative_to(root).as_posix()),
                  "response_ref":ref(root,rsppath.relative_to(root).as_posix())})
                artifacts.extend([reqpath,rsppath])
            for snapshot in context: need(ref(root,snapshot["path"])==snapshot,"READBACK_CONTEXT_DRIFT_DURING_GETS")
            return {"artifact_paths":artifacts,"pair_refs":pair,"request_count":2,"function_invocations":0}
        receipt=run_action(root,"auxiliary-qualified-config-readbacks-v2",
          [str(root/producer_path),"--root",str(root),"--execute-readback"],callback,
          inputs=inputs,why="Strict current W/T pair loader checks then two exact qualified function configuration readbacks; no invocation")
        need(receipt.get("status")=="SUCCEEDED","READBACK_ACTION_FAILED")
        terminal=ref(root,"evidence/actions/"+receipt["action_id"]+"/terminal.json")
        proof={"schema":"current-auxiliary-role-config-readbacks-v2","status":"ACTUAL_QUALIFIED_OUTPUT_CONFIG_READBACKS_V2",
          "producer_ref":producer,"context_refs":context,"pair_refs":pair,"parent_identity":identity,
          "functions":functions,"qualification_ref":next(x for x in receipt["outputs"] if x["path"].endswith("strict-current-pair-qualification.json")),
          "action_terminal_ref":terminal,"rows":rows,"request_count":2,"function_invocations":0,
          "runtime_bridge_status":bridge["status"],"campaign_admission":False}
        d=root/"Q/current-auxiliary-role-pair-install-v1/readbacks"; d.mkdir(parents=True,exist_ok=True)
        proofpath=d/(receipt["action_id"]+"-readback-proof.json"); atomic_create_json(proofpath,proof)
        print(json.dumps({"status":proof["status"],"proof_ref":ref(root,proofpath.relative_to(root).as_posix()),"action_terminal_ref":terminal,
          "functions":functions,"function_invocations":0},sort_keys=True,indent=2))

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--root",type=Path,default=ROOT);ap.add_argument("--execute-readback",action="store_true");a=ap.parse_args()
    if not a.execute_readback: print(json.dumps({"status":"PREPARATION_ONLY","would_read":"exactly two version-qualified function configurations","invocations":0,"root":str(a.root)},sort_keys=True))
    else: produce(a.root)
