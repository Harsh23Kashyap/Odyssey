"""Apply one explicit Q-only literal correction and run full actual read-only preflight."""
from pathlib import Path
import hashlib,json,shutil,subprocess,sys
r=Path(__file__).resolve().parents[1];b=r/'Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4'
patch=r/sys.argv[1];assert patch.is_relative_to(r/'Q') and not patch.is_symlink();d=json.loads(patch.read_text());assert d['schema']=='runtime99-reviewed-graph-literal-patch-v1' and d['campaign_id']=='lambda-granular-v3-capture-r10'
h=b/'history'/d['history_name'];assert '/' not in d['history_name'];h.mkdir()
for n in ('preflight_v4.py','issue_graph_input_manifest_v4.py','emit_graph_pack_v4.py'):shutil.copyfile(b/n,h/n)
shutil.copyfile(patch,h/'applied-patch.json')
p=b/'preflight_v4.py';s=p.read_text();oldsha=hashlib.sha256(s.encode()).hexdigest()
for row in d['replacements']:
 assert s.count(row['old'])==1,row['old'];s=s.replace(row['old'],row['new'])
p.write_text(s);newsha=hashlib.sha256(p.read_bytes()).hexdigest()
for n in ('issue_graph_input_manifest_v4.py','emit_graph_pack_v4.py'):
 p=b/n;t=p.read_text();assert oldsha in t;p.write_text(t.replace(oldsha,newsha))
print(json.dumps({'patch_path':str(patch.relative_to(r)),'patch_sha256':hashlib.sha256(patch.read_bytes()).hexdigest(),'preflight_sha256':newsha}),flush=True)
subprocess.run([sys.executable,'-B',str(b/'issue_graph_input_manifest_v4.py'),'--publication-action-id','9c16ef3071364fbeb57a8a7c9045dbf4'],cwd=r,check=True)
