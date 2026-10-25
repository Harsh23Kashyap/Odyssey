from pathlib import Path
import json,hashlib,subprocess,sys
R=Path('.').resolve();H=Path(__file__).resolve().parent
old=R/'evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/full-truststore-v1'
receipt=json.loads((old/'run-002-work/preparation-receipt.json').read_text())
candidate=H/'candidate-run002'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
argv=[sys.executable,str(old/'prepare_full_truststore_run001.py'),'--parent-disk',receipt['parent_disk']['path'],'--parent-seal',receipt['parent_seal']['path'],'--parent-guard-receipt',receipt['parent_guard_receipt']['path'],'--parent-sha256',receipt['parent_disk']['sha256'],'--candidate-root',str(candidate),'--candidate-manifest-sha256',sha(candidate/'candidate-manifest.json'),'--host-guard',receipt['host_guard']['path'],'--work-dir',str(H/'run002-work'),'--output-share',str(H/'run002-output'),'--run-label','run-002']
print(json.dumps({'argv':argv,'parent_context_is_historical_lifecycle_only':True}),flush=True)
subprocess.run(argv,cwd=R,check=True)
