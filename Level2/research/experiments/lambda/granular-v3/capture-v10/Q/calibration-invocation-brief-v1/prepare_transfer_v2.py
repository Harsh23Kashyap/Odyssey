import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
aid='6867904d-a8cd-4d5f-b978-3d69b854713d'; cell='Q3-sf10-m1769-n1'
ledger=ROOT/'evidence/raw/calibration.jsonl'; offset=0; found={}
for n,raw in enumerate(ledger.open('rb'),1):
 if aid.encode() in raw:
  row=json.loads(raw)
  if row.get('record_type')=='OUTCOME': found={'line':n,'byte_offset':offset,'byte_length':len(raw),'row_sha256':hashlib.sha256(raw).hexdigest(),'row':row}; break
 offset+=len(raw)
assert found
out=found['row']; obs=out['observation']; base=Path('evidence/attempts/calibration')/cell/aid
request=json.loads((ROOT/base/'request.json').read_text()); assert request.get('mode')=='fetch_only'
join=json.loads((ROOT/base/'application-timing-join.json').read_text()); trace=json.loads((ROOT/base/'trace-audit.json').read_text())
def ref(rel):
 b=(ROOT/rel).read_bytes(); return {'path':rel.as_posix(),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
refs=[ref(base/x) for x in ['request.json','application-timing-join.json','trace-audit.json','artifact-index.json']]
refs.append(ref(Path('evidence/raw/calibration.jsonl')))
stages=join['model_stages_ns']; boundary=obs['application_completion']
data={'schema_version':2,'label':'fetch-only conditioning transfer; no query execution','attempt_id':aid,'cell_id':cell,'cohort':out['cohort'],'request_mode':'fetch_only','memory_mb':obs['actual_memory_mb'],'source_outcome_row':{k:v for k,v in found.items() if k!='row'},'controller_round_trip_ns':out['controller_round_trip_ns'],'application_boundary':boundary['boundary'],'application_stage_ns':stages,'trace':{'integrity':trace['trace_integrity_status'],'full_get_proof_complete':trace['full_get_proof_complete'],'inclusive_overlapping_duration_sums_ns':trace['inclusive_overlapping_duration_sums_ns'],'warning':trace['warning']},'query_plan_join_decompression_metrics':'NOT_APPLICABLE: request mode fetch_only; table-footprint transfer only','interpretation':'Handler/fetch/verification durations describe transfer and integrity verification. No SQL plan was built and no query/join/decompression execution occurred. Do not use as query or join timing. Stage intervals overlap with trace nested sums; elapsed work is not OS CPU time and must not be added as wall time.','refs':refs}
(ROOT/'Q/calibration-invocation-brief-v1/transfer-only-brief-v2.json').write_text(json.dumps(data,indent=2,sort_keys=True)+'\n')
lines=[f"# Transfer-only conditioning invocation: `{cell}`","",f"Attempt `{aid}` is explicitly `fetch_only` (conditioning; not a retained/qualification query). It measures table-footprint transfer and verification only.","",f"Controller round trip: {out['controller_round_trip_ns']} ns. Application boundary: `{boundary['boundary']}`.","","Measured application outer stages (ns):"]
lines += [f"- `{k}`: {v}" for k,v in stages.items()]
lines += ["","SQL plan construction, query execution, joins, and decompression timings are **NOT APPLICABLE** for this request mode; this is not a missing query-metrics capture.",f"Trace integrity `{trace['trace_integrity_status']}`; full GET proof complete `{trace['full_get_proof_complete']}`. {trace['warning']}","","Outcome row binding: line %(line)s, byte offset %(byte_offset)s, length %(byte_length)s, SHA-256 `%(row_sha256)s`."%found,"","Evidence refs:"]
lines += [f"- `{x['path']}` SHA-256 `{x['sha256']}`" for x in refs]
(ROOT/'Q/calibration-invocation-brief-v1/transfer-only-brief-v2.md').write_text('\n'.join(lines)+'\n')
