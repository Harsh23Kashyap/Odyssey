"""Preserve mode-bearing contract provenance while checking exact pinned content refs."""
from pathlib import Path
import hashlib,shutil,subprocess,sys
r=Path(__file__).resolve().parents[1];b=r/'Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4';h=b/'history/pre-contract-mode-projection-v1';h.mkdir()
for n in ('preflight_v4.py','issue_graph_input_manifest_v4.py','emit_graph_pack_v4.py'):shutil.copyfile(b/n,h/n)
p=b/'preflight_v4.py';raw=p.read_bytes();oldsha=hashlib.sha256(raw).hexdigest();s=raw.decode()
start=s.index('    _need(contract.get("base_source_contract_ref") == V8_BASE_CONTRACT')
end=s.index('\n    # The two component candidates',start)
s=s[:start]+'''    for key, exact in (("base_source_contract_ref", V8_BASE_CONTRACT),
                       ("v8_candidate_ref", V8_CANDIDATE), ("v8_root_review_ref", V8_REVIEW)):
        supplied = contract.get(key)
        _need(isinstance(supplied, dict) and set(supplied) in
              ({"path", "bytes", "sha256"}, {"path", "bytes", "sha256", "mode"}),
              "SOURCE_CONTRACT_V8_LINEAGE_REF_SHAPE:" + key)
        content_ref = {field: supplied[field] for field in ("path", "bytes", "sha256")}
        _fixed_ref(root, content_ref, exact, "contract-" + key, 32 * 1024 * 1024)
        if "mode" in supplied:
            _need(type(supplied["mode"]) is int and supplied["mode"] ==
                  stat.S_IMODE((root / exact["path"]).stat().st_mode),
                  "SOURCE_CONTRACT_V8_LINEAGE_MODE:" + key)
''' +s[end:]
p.write_text(s);newsha=hashlib.sha256(p.read_bytes()).hexdigest()
for n in ('issue_graph_input_manifest_v4.py','emit_graph_pack_v4.py'):
 p=b/n;t=p.read_text();assert oldsha in t,n;p.write_text(t.replace(oldsha,newsha))
print('Preserved prior V4 tools; projected exact lineage ref identity and independently verified declared modes',flush=True)
subprocess.run([sys.executable,'-B',str(b/'issue_graph_input_manifest_v4.py'),'--publication-action-id','9c16ef3071364fbeb57a8a7c9045dbf4'],cwd=r,check=True)
