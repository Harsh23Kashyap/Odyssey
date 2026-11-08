"""Preserve why the uninstalled orchestration facade was superseded."""
import hashlib,json
from pathlib import Path
root=Path(__file__).resolve().parents[1];base=root/'Q/runbook-orchestration-facade-candidate-v3'
refs=[]
for rel in ('python/campaign.py','python/orchestrator.py'):
 p=base/rel;raw=p.read_bytes();refs.append({'path':str(p.relative_to(root)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
out=base/'root-review-v1';out.mkdir(exist_ok=False)
r={'status':'REJECTED_FOR_INSTALLATION_SUPERSEDED_BY_MINIMAL_BACKEND_PATCH','candidate_refs':refs,'findings':['Proposed sealed-run orchestration used public timestamped step receipts and would expose reserve block duration if installed','Input binding silently omitted some external or missing declared files and some supported input flags','A successful step receipt could precede later failure to verify a gate or child action receipt','Actual child execution buffered stdout and stderr without a bound and discarded stderr details','Entrypoint retained duplicate dead v2 definitions'],'decision':'Use the existing normal backend action receipts, gate checks and sealed recorder; patch only the exact historical stress alias checkpoint as part of the reviewed controller transition','actual_reserve_access':False,'actual_worker_dispatch_by_candidate':False,'installation':False,'gate_written':False,'replacement':'Q/run-until-qualification-backend-candidate-v4/manifest-v4.json'}
(out/'review.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
