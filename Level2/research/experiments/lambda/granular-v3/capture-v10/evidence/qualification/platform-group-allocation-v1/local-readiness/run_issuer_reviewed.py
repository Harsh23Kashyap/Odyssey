from pathlib import Path
import hashlib,subprocess,sys,json
R=Path('.').resolve();H=Path(__file__).resolve().parent;P=H.parent/'full-pressure'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
archive=next((P/'run002-output').glob('*.tar.gz'));side=archive.with_name(archive.name[:-7]+'.receipt.json');audit=P/'independent-audit-run002-v1.json';prep=P/'run002-work/preparation-receipt.json';guard=P/'run002-work/host-guard-simultaneous-full-truststore-v1-run-002.json'
assert sha(audit)=='2706be9a0dd4f2deda1f3bf11b1b8ab38855825240ec12d7a348f98f9770273b';assert sha(archive)=='dd8e3560529a840c16d7b39efb16dfc20d221fa99f9e30903dd93fd6ad9adebe'
argv=[sys.executable,str(H/'prepare_local_readiness_candidate_v1.py'),'--freeze-sha256','8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3','--manifest-sha256','058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976','--canonical-sha256','1d11d11b7d832ddab2d212ef786dc216d085f9f57dbf4fd69b69589b56e90ddd']
for name,p in [('pressure-audit',audit),('pressure-archive',archive),('pressure-sidecar',side),('pressure-preparation',prep),('pressure-host-guard',guard)]:argv+=['--'+name,str(p),'--'+name+'-sha256',sha(p)]
print(json.dumps({'argv':argv,'canonical_mutation_requested':False}),flush=True);subprocess.run(argv,cwd=R,check=True)
