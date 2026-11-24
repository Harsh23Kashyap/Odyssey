"""Run existing source-binding checks in order; never dispatch a query."""
from pathlib import Path
import subprocess,sys,json
root=Path(__file__).resolve().parents[2];case=Path(__file__).resolve().parent
commands=[('operator-mapping',['python/campaign.py','operator-mapping']),('rebind-existing-reviews',[str((case/'rebind_existing_reviews.py').relative_to(root))]),('renew-existing-activations',[str((case/'renew_existing_activation_bindings.py').relative_to(root))])]
for name,args in commands:
 print(json.dumps({'state':'RUNNING','operation':name}),flush=True)
 with (case/(name+'-v1.log')).open('xb') as out:
  subprocess.run([sys.executable,*args],cwd=root,stdout=out,stderr=subprocess.STDOUT,check=True)
 print(json.dumps({'state':'SUCCEEDED','operation':name}),flush=True)
