"""Carry the actual hash-pinned historical review flag without granting authority."""
from pathlib import Path
import hashlib,shutil,subprocess,sys
r=Path(__file__).resolve().parents[1];b=r/'Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4';h=b/'history/pre-historical-authority-output-v1';h.mkdir()
p=b/'issue_graph_input_manifest_v4.py';shutil.copyfile(p,h/p.name);s=p.read_text();old='    validation = module.validate_manifest(root, manifest)\n';new=old+'    manifest["v8_source_review_deployment_authorization"] = ref_json(root, module.V8_REVIEW)["deployment_authorized"]\n';assert s.count(old)==1;p.write_text(s.replace(old,new))
subprocess.run([sys.executable,'-B',str(p),'--publication-action-id','9c16ef3071364fbeb57a8a7c9045dbf4'],cwd=r,check=True)
