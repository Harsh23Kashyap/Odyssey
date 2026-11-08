"""Validate optional contract file modes without changing strict public ref shapes."""
from pathlib import Path
import hashlib,shutil,subprocess,sys
r=Path(__file__).resolve().parents[1];b=r/'Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4';h=b/'history/pre-component-mode-projection-v1';h.mkdir()
for n in ('preflight_v4.py','issue_graph_input_manifest_v4.py','emit_graph_pack_v4.py'):shutil.copyfile(b/n,h/n)
p=b/'preflight_v4.py';s=p.read_text();oldsha=hashlib.sha256(s.encode()).hexdigest()
needle='def _fixed_ref(root: Path, supplied: dict, expected: dict, label: str,'
helper='''def _contract_ref(root: Path, supplied: dict, maximum: int) -> tuple[dict, bytes]:
    _need(isinstance(supplied, dict) and set(supplied) in
          ({"path", "bytes", "sha256"}, {"path", "bytes", "sha256", "mode"}), "CONTRACT_REF_SHAPE")
    identity = {field: supplied[field] for field in ("path", "bytes", "sha256")}
    actual, raw = _actual_ref(root, identity, maximum)
    if "mode" in supplied:
        _need(type(supplied["mode"]) is int and supplied["mode"] ==
              stat.S_IMODE((root / identity["path"]).stat().st_mode), "CONTRACT_REF_MODE")
    return actual, raw


'''
assert s.count(needle)==1;s=s.replace(needle,helper+needle)
for old,new in [('_actual_ref(root, contract.get(candidate_key), 2 * 1024 * 1024)','_contract_ref(root, contract.get(candidate_key), 2 * 1024 * 1024)'),('_actual_ref(root, contract.get(review_key), 512 * 1024)','_contract_ref(root, contract.get(review_key), 512 * 1024)')]:assert old in s;s=s.replace(old,new)
p.write_text(s);newsha=hashlib.sha256(p.read_bytes()).hexdigest()
for n in ('issue_graph_input_manifest_v4.py','emit_graph_pack_v4.py'):
 p=b/n;t=p.read_text();assert oldsha in t;p.write_text(t.replace(oldsha,newsha))
subprocess.run([sys.executable,'-B',str(b/'issue_graph_input_manifest_v4.py'),'--publication-action-id','9c16ef3071364fbeb57a8a7c9045dbf4'],cwd=r,check=True)
