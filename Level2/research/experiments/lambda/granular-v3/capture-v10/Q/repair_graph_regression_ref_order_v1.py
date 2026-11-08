"""Keep the frozen regression-ref order while checking uniqueness and approved origins."""
from pathlib import Path
import hashlib,shutil,subprocess,sys
r=Path(__file__).resolve().parents[1];b=r/'Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4';h=b/'history/pre-regression-ref-order-v1';h.mkdir()
for n in ('preflight_v4.py','issue_graph_input_manifest_v4.py','emit_graph_pack_v4.py'):shutil.copyfile(b/n,h/n)
p=b/'preflight_v4.py';s=p.read_text();oldsha=hashlib.sha256(s.encode()).hexdigest()
old='''          and [row.get("path") for row in regression_refs] ==
              sorted({row.get("path") for row in regression_refs}),'''
new='''          and len({row.get("path") for row in regression_refs}) == len(regression_refs),'''
assert s.count(old)==1;s=s.replace(old,new);p.write_text(s);newsha=hashlib.sha256(p.read_bytes()).hexdigest()
for n in ('issue_graph_input_manifest_v4.py','emit_graph_pack_v4.py'):
 p=b/n;t=p.read_text();assert oldsha in t;p.write_text(t.replace(oldsha,newsha))
subprocess.run([sys.executable,'-B',str(b/'issue_graph_input_manifest_v4.py'),'--publication-action-id','9c16ef3071364fbeb57a8a7c9045dbf4'],cwd=r,check=True)
