"""Remove a draft output field that the historical review never recorded."""
from pathlib import Path
import shutil,subprocess,sys
r=Path(__file__).resolve().parents[1];b=r/'Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4';h=b/'history/pre-remove-unrecorded-authority-v1';h.mkdir();p=b/'issue_graph_input_manifest_v4.py';shutil.copyfile(p,h/p.name);s=p.read_text()
a='    manifest["v8_source_review_deployment_authorization"] = ref_json(root, module.V8_REVIEW)["deployment_authorized"]\n';z='''                      "v8_source_review_deployment_authorization":
                          manifest["v8_source_review_deployment_authorization"],
'''
assert s.count(a)==s.count(z)==1;p.write_text(s.replace(a,'').replace(z,''))
subprocess.run([sys.executable,'-B',str(p),'--publication-action-id','9c16ef3071364fbeb57a8a7c9045dbf4'],cwd=r,check=True)
