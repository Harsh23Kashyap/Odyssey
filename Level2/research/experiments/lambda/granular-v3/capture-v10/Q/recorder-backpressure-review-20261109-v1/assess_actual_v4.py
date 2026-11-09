"""Replay staged assessment from exact raw records/files, without cloud calls."""
import json,hashlib,datetime
from pathlib import Path
from capacity_loss_candidate import assess,strict_json
OUT=Path(__file__).resolve().parent;CAP=OUT.parents[1];AID='2f495869-014d-4cc3-a224-35f142190820'
raws={};rows={}
for line in (CAP/'evidence/raw/overhead.jsonl').read_bytes().splitlines():
 r=strict_json(line)
 if r.get('attempt_id')==AID and r.get('record_type') in ['DISPATCH','OUTCOME']:
  key={'DISPATCH':'dispatch','OUTCOME':'outcome'}[r['record_type']];assert key not in rows;rows[key]=r;raws[key]=line
base=(CAP/rows['outcome']['artifact_index_path']).parent
for key,name in [('request','request.json'),('artifact_index','artifact-index.json'),('helper','helper-capture-join.json'),('auditor','trace-auditor-receipt.json')]:raws[key]=(base/name).read_bytes();rows[key]=strict_json(raws[key])
raws['preservation']=(OUT/'archive-check-result.json').read_bytes();rows['preservation']=strict_json(raws['preservation'])
result=assess(*(rows[k] for k in ['dispatch','outcome','request','artifact_index','helper','auditor','preservation']),raws);result['checked_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat();result['candidate_source_sha256']=hashlib.sha256((OUT/'capacity_loss_candidate.py').read_bytes()).hexdigest();result['test_source_sha256']=hashlib.sha256((OUT/'test_capacity_loss_candidate.py').read_bytes()).hexdigest();result['tests_run']='9 unittest methods; semantic mutations, duplicate JSON/inventory, unsafe paths, raw hash distinction and boolean/numeric alias rejection';(OUT/'candidate-real-assessment-v4.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
