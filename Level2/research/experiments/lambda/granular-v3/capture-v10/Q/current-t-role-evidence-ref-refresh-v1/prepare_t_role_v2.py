#!/usr/bin/env python3
"""Prepare and active-loader-check a Q-only T qualification ref refresh.

Root-reviewed successor uses active-validator negative checks. It creates a new
isolated candidate; it never edits the materializer output or canonical roles.
"""
import hashlib, importlib, json, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QDIR = ROOT / "Q/current-t-role-evidence-ref-refresh-v1"
OLD_DIR = ROOT / "Q/current-t-role-materializer-v1/materialized-current-v2"
PRESERVED = "Q/current-output-role-pretransition-source-bytes-v1/evidence/source/freeze.json"
OLD_FREEZE = "evidence/source/freeze.json"
OLD_FREEZE_SHA = "c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"
OLD_ROLE_SHA = "325885b7a30225a9dce53d331963ff0a739ae8c15b0099e8e4f64a0586adc50a"
OLD_QUAL_SHA = "f04459afb49bd0a88816a1c7e59fae72e0e007a4c795e9cab7e144d1df978a5b"
W_ROLE = "Q/current-output-role-portable-manifest-v2/output-role.json"
W_ROLE_SHA = "c98da22fb49ff54e8514aa646c838b079e8e161f64a07ac1566bbf5b92df0c35"
ACTIVE = {
    "campaign": "c064fee7ee753365dc70942e4bc793ca3a07983e0a97d3595fb22bd1ab5ae3b4",
    "controller": "b1660d9a30ca31e88909523022a92406ff8de595dc9b64ede46a104d1f2067bc",
    "deployment_generation": "7c5695faa4c649b239d8f95dd6a869dc02f257842f030413008b30e203ab6871",
    "worker_roles": "b0637306574b442bee352dfb2eb3931a744e1b36dc74ec118bdb2c2919dc8ec5",
    "auxiliary_roles": "27eabfa090526252abe331cc1768443cb4bcfb8cf9d1dd4541aef2354466939d",
    "t_witness": "a38ed0f39bf26e3a8249108279584cef7a5b87158bff0057a43fe8827d6c2d61",
}

def sha(b): return hashlib.sha256(b).hexdigest()
def ref(path):
    p = ROOT / path
    if p.is_symlink() or not p.is_file(): raise ValueError("INPUT_MISSING_OR_SYMLINK:" + path)
    return {"path": path, "sha256": sha(p.read_bytes()), "bytes": p.stat().st_size}
def dump(path, obj):
    data = (json.dumps(obj, sort_keys=True, indent=2) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f: f.write(data); f.flush(); os.fsync(f.fileno())
    return sha(data), len(data)
def need(ok, code):
    if not ok: raise ValueError(code)

def main():
    need(ROOT.name == "capture-v10" and (ROOT / "python/campaign.py").is_file(), "ROOT_SCOPE")
    run = QDIR / "prepared-r1"
    run.mkdir(mode=0o700)  # exclusive: no retries or overwrite
    started = {"schema":"current-t-role-evidence-ref-refresh-run-v1", "status":"STARTED",
               "authority":{"AWS":False,"Lambda":False,"canonical_role_write":False,"gate_write":False,
                            "native_write":False,"reserve":False,"source_write":False},
               "observed_unix":time.time(), "scope":"Q-only candidate derivation and strict local active-loader validation"}
    dump(run / "STARTED.json", started)
    try:
        sys.path.insert(0, str(ROOT / "python"))
        modules = {n: importlib.import_module(n) for n in ACTIVE}
        for n, expected in ACTIVE.items():
            mod = modules[n]
            need(Path(mod.__file__).resolve() == (ROOT / "python" / (n + ".py")).resolve(), "MODULE_ORIGIN:"+n)
            need(sha(Path(mod.__file__).read_bytes()) == expected, "MODULE_SHA:"+n)
        oldm = json.loads((OLD_DIR / "auxiliary-t-role.json").read_bytes())
        oldqraw = (OLD_DIR / "qualification.json").read_bytes()
        oldq = json.loads(oldqraw)
        need(sha((OLD_DIR / "auxiliary-t-role.json").read_bytes()) == OLD_ROLE_SHA, "OLD_ROLE_DRIFT")
        need(sha(oldqraw) == OLD_QUAL_SHA, "OLD_QUALIFICATION_DRIFT")
        preserved = ref(PRESERVED)
        need(preserved["sha256"] == OLD_FREEZE_SHA and preserved["bytes"] == 15145652, "PRESERVED_FREEZE_DRIFT")
        need(ref("Q/current-output-role-pretransition-source-bytes-v1/receipt-v1.json")["sha256"] == "f2cd45994d73bf7cb0e5c98b2a7aedebeb71091e725bbf18a2e99b5a46aebe3b", "PRESERVATION_RECEIPT_DRIFT")
        preservation = json.loads((ROOT / "Q/current-output-role-pretransition-source-bytes-v1/receipt-v1.json").read_bytes())
        need(preservation.get("status") == "EXACT_BYTES_PRESERVED_NO_SOURCE_TRANSITION_OR_DEPLOYMENT" and preservation.get("canonical_source_changed") is False and preservation.get("deployment_authorized") is False, "PRESERVATION_RECEIPT_INVALID")
        old_rows = [r for r in oldq.get("evidence", []) if r == {"path":OLD_FREEZE,"sha256":OLD_FREEZE_SHA}]
        need(len(old_rows) == 1, "STALE_EVIDENCE_ROW_NOT_UNIQUE")
        # Exercise the active evidence validator on altered path/hash references.
        for bad_ref in ({"path":PRESERVED,"sha256":"0"*64},
                        {"path":"Q/current-t-role-evidence-ref-refresh-v1/nonexistent-freeze.json","sha256":OLD_FREEZE_SHA}):
            try: modules["auxiliary_roles"].bound(ROOT,bad_ref)
            except ValueError as e: need(str(e)=="T_REFERENCE_CHANGED","ACTIVE_NEGATIVE_UNEXPECTED:"+str(e))
            else: raise ValueError("ACTIVE_NEGATIVE_REFERENCE_ACCEPTED")
        # The original mutable canonical ref is not required to remain readable; the preserved bytes are authoritative.
        newq = json.loads(oldqraw)
        rows = list(newq["evidence"])
        i = next(i for i,r in enumerate(rows) if r == old_rows[0])
        rows[i] = {"path":PRESERVED,"sha256":OLD_FREEZE_SHA}
        newq["evidence"] = rows
        qpath = run / "qualification.json"
        qsha, qbytes = dump(qpath, newq)
        qrel = qpath.relative_to(ROOT).as_posix()
        newm = json.loads(json.dumps(oldm))
        newm["qualification"] = {"path":qrel,"sha256":qsha}
        mpath = run / "auxiliary-t-role.json"
        msha, mbytes = dump(mpath, newm)
        # Resolve the current auxiliary operation through the active runtime-99 bridge.
        campaign, controller = modules["campaign"], modules["controller"]
        cfg = campaign.configuration(ROOT)
        worker = controller.build_artifact_path(ROOT, "worker_package_path", "worker.zip")
        layer = controller.build_artifact_path(ROOT, "telemetry_layer_path", "telemetry-layer.zip")
        generation, bridge = controller.resolve_operation_generation(ROOT, cfg, worker, layer, purpose="auxiliary")
        idx = modules["deployment_generation"].load_generation_index(generation, cfg)
        identity = {"source_freeze_sha256":generation.source_freeze_sha256,
                    "build_manifest_sha256":generation.build_manifest_sha256,
                    "worker_package_sha256":generation.worker_package_sha256,
                    "telemetry_layer_sha256":generation.telemetry_layer_sha256,
                    "telemetry_layer_arn":(idx.get("telemetry_layer") or {}).get("arn")}
        need(identity == oldm["main_identity"] and bridge is not None, "RUNTIME99_BRIDGE_IDENTITY_DRIFT")
        wref = ref(W_ROLE); need(wref["sha256"] == W_ROLE_SHA, "W_ROLE_DRIFT")
        output = modules["worker_roles"].load_output_role(ROOT, cfg, Path(W_ROLE), main_identity=identity)
        workloads = json.loads((ROOT / "config/workloads.json").read_bytes())
        tref = {"path":mpath.relative_to(ROOT).as_posix(),"sha256":msha}
        loaded = modules["auxiliary_roles"].load_t_role(ROOT, tref, workloads, identity, output)
        need(len(loaded["cells"]) == 112, "ACTIVE_T_LOADER_CELL_COUNT")
        before = {"qualification_sha256":OLD_QUAL_SHA,"role_sha256":OLD_ROLE_SHA,
                  "qualification_ref":oldm["qualification"],"evidence_row":old_rows[0]}
        after = {"qualification_sha256":qsha,"role_sha256":msha,
                 "qualification_ref":newm["qualification"],"evidence_row":rows[i]}
        refs = {"old_qualification":ref("Q/current-t-role-materializer-v1/materialized-current-v2/qualification.json"),
                "old_role":ref("Q/current-t-role-materializer-v1/materialized-current-v2/auxiliary-t-role.json"),
                "preserved_freeze":preserved,"preservation_receipt":ref("Q/current-output-role-pretransition-source-bytes-v1/receipt-v1.json"),
                "w_role":wref,"active_source_freeze":ref("evidence/source/freeze.json"),
                "runtime99_index":ref("evidence/deployment/generations/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json")}
        result = {"schema":"current-t-role-evidence-ref-refresh-result-v1","status":"ACTIVE_W_AND_T_LOADERS_ACCEPT_REFRESHED_Q_CANDIDATE",
                  "before":before,"after":after,"only_changes":["qualification.evidence historical freeze row path","role.qualification.path","role.qualification.sha256"],
                  "active_loader":{"W":"PASS","T":"PASS","T_cells":len(loaded["cells"]),"runtime_bridge_status":bridge.get("status")},
                  "refs":refs,"candidate":{"qualification":{"path":qrel,"sha256":qsha,"bytes":qbytes},
                    "role":{"path":mpath.relative_to(ROOT).as_posix(),"sha256":msha,"bytes":mbytes}},
                  "authority":started["authority"]}
        dump(run / "before-after-diff-and-refs.json", result)
        dump(run / "terminal.json", {"schema":"current-t-role-evidence-ref-refresh-terminal-v1","status":"SUCCEEDED","active_loader_validation":"PASS","canonical_role_write":False,"gate_write":False,"source_or_native_write":False,"AWS_or_Lambda":False})
        print(json.dumps({"run":str(run),"status":result["status"],"new_role_sha256":msha,"new_qualification_sha256":qsha},sort_keys=True))
    except Exception as exc:
        dump(run / "error.json", {"schema":"current-t-role-evidence-ref-refresh-error-v1","status":"FAILED","error":type(exc).__name__+":"+str(exc)})
        dump(run / "terminal.json", {"schema":"current-t-role-evidence-ref-refresh-terminal-v1","status":"FAILED","reason":type(exc).__name__+":"+str(exc),"authority":started["authority"]})
        raise

if __name__ == "__main__": main()
