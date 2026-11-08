import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
ATTEMPT='3772403c-53a1-45b0-a022-eaa56a94a849'; CELL='Q3-sf2-m10240-n1'
base=Path('evidence/attempts/readiness')/CELL/ATTEMPT
index=json.loads((ROOT/base/'trace/trace-index.json').read_text())
audit=json.loads((ROOT/base/'trace-audit.json').read_text())
artifact=json.loads((ROOT/base/'artifact-index.json').read_text())
row=None; dispatch=None
for raw in (ROOT/'evidence/raw/readiness.jsonl').open('rb'):
 if ATTEMPT.encode() in raw:
  d=json.loads(raw)
  if d.get('record_type')=='DISPATCH': dispatch=d
  if d.get('record_type')=='OUTCOME': row=raw; outcome=d
assert row is not None and dispatch['deployment_identity']['function_name'].startswith('harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75-')
remote={x['remote_verification']['key']:x for x in artifact['artifacts'] if 'remote_verification' in x}
chunks=[]
for chunk in index['chunks'][:2]:
 key=f"campaigns/lambda-granular-v3-capture-r10/readiness/{CELL}/{ATTEMPT}/trace/{chunk['filename']}"
 meta=json.loads((ROOT/base/'trace'/f"{chunk['filename']}.gz.gzip-meta.json").read_text())
 proof=remote[key]
 chunks.append({'ordinal':chunk['ordinal'],'path':str(base/'trace'/chunk['filename']),'local_payload_present':(ROOT/base/'trace'/chunk['filename']).exists(),'remote_key':key,'bucket':proof['remote_verification']['bucket'],'expected_bytes':proof['remote_verification']['bytes'],'expected_sha256':proof['remote_verification']['sha256'],'etag':proof['remote_verification']['etag'],'version_id':proof['remote_verification']['version_id'],'compressed_bytes_estimate':meta['compressed_bytes'],'compressed_sha256':meta['compressed_sha256'],'decoded_sha256':meta['decoded_sha256']})
def ref(rel):
 b=(ROOT/rel).read_bytes(); return {'path':rel.as_posix(),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
refs=[ref(base/'trace/trace-index.json'),ref(base/'trace-audit.json'),ref(base/'artifact-index.json'),ref(Path('evidence/raw/readiness.jsonl'))]
candidate={'schema_version':1,'status':'NO_PAGE_SAMPLE_EXTRACTED_LOCAL_TRACE_PAYLOAD_ABSENT','attempt_id':ATTEMPT,'cell_id':CELL,'dispatch_identity':dispatch['deployment_identity'],'qualification':{'benchmark_eligible':outcome['qualification']['benchmark_eligible'],'query_correct':outcome['observation']['query_correct'],'trace_complete':outcome['observation']['trace_complete']},'trace_audit':{'complete':audit['complete'],'identity_coverage':audit['identity_coverage'],'page_events':{k:v for k,v in audit['boundary_event_counts'].items() if k.startswith('parquet.page.') or k in ('parquet.codec.decompress','parquet.codec.bytes','parquet.values.decode')}},'candidate_chunks':chunks,'bounded_read_plan':{'max_gets':2,'max_remote_bytes':sum(x['expected_bytes'] for x in chunks),'request_attempts_per_get':1,'profile':'edinburgh-shyam','region':'us-west-1','account':'356764711652','bucket':'harsh-lambda-full-v1-356764711652','saved_forecast':ref(Path('Q/historical-inactive-artifact-preservation-v4/tariff-snapshots-v1/launch-forecast.json')),'cost_upper_bound_usd':2*4.4e-7+sum(x['expected_bytes'] for x in chunks)/1024**3*0.09},'reason_no_get':'The requested controller-runtime venv was not found in the project hierarchy; no authenticated S3 call made. Current interpreter has boto3, but task requested the dedicated venv, so remote reads remain unstarted.','refs':refs}
out=ROOT/'Q/parquet-codec-example-v1'; out.mkdir(exist_ok=True)
(out/'candidate.json').write_text(json.dumps(candidate,indent=2,sort_keys=True)+'\n')
lines=[f"# Parquet codec/page example candidate: `{CELL}`","",f"Current-generation readiness attempt `{ATTEMPT}` was qualified and its trace audit is complete. The audit confirms page and codec events, but no raw chunk payload is available locally; only index, gzip metadata, and remote full-object proofs are present. **No codec/page example is asserted.**","",f"Trace audit reports {audit['identity_coverage']['distinct_pages']} distinct pages and complete page identity coverage. Boundary counts: `parquet.codec.decompress`={audit['boundary_event_counts'].get('parquet.codec.decompress')}, `parquet.codec.bytes`={audit['boundary_event_counts'].get('parquet.codec.bytes')}, `parquet.page.sizes`={audit['boundary_event_counts'].get('parquet.page.sizes')}, `parquet.values.decode`={audit['boundary_event_counts'].get('parquet.values.decode')}.","","Two smallest ordinal chunk objects form a bounded possible follow-up (2 GETs; full object bytes, ETags, SHA-256, gzip metadata, and proof refs are listed in candidate.json). Total planned remote payload is capped by their exact expected object sizes; single SDK attempt per GET. Saved forecast used: archived tariff snapshot. Cost upper bound includes up to 16 MiB internet egress plus two S3 GET requests.","","No S3 call was made: the dedicated controller-runtime venv was not located. The system interpreter has boto3, but I did not substitute it for the explicitly requested runtime. No STARTED remote-read receipt exists because no remote read was started.","","After approved environment is located, read only the two listed exact keys, verify expected size and complete SHA-256, retain selected bytes, then run pinned `python/trace_reader.py` against an assembled temporary index. Select an actual event with its existing file/row-group/column/page identities and report codec, compressed and output sizes only where recorded. Never infer a probe side or page ID.","","Source references:"]
lines += [f"- `{x['path']}` SHA-256 `{x['sha256']}`" for x in refs]
(out/'candidate.md').write_text('\n'.join(lines)+'\n')
