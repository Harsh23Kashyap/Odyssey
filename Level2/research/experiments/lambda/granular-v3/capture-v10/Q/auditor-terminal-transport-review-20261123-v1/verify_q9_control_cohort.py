"""Verify accepted tracing-off Q9 cohorts without claiming instrumented traces."""
from pathlib import Path
import argparse,datetime,hashlib,json
ROOT=Path(__file__).resolve().parents[2];CASE=Path(__file__).resolve().parent
parser=argparse.ArgumentParser();parser.add_argument('--cell-id',required=True,choices=['Q9-sf2-m6144-n2-off','Q9-sf1-m10240-n2-off']);parser.add_argument('--end-offset',required=True,type=int);args=parser.parse_args()
start=840429566;ledger=ROOT/'evidence/raw/overhead.jsonl';assert start<args.end_offset<=ledger.stat().st_size and args.end_offset-start<=32*1024*1024
with ledger.open('rb') as stream:stream.seek(start);raw=stream.read(args.end_offset-start)
assert len(raw)==args.end_offset-start and raw.endswith(b'\n')
offset=start;outcomes=[]
for line in raw.splitlines(keepends=True):
    row=json.loads(line);following=offset+len(line)
    if row.get('cell_id')==args.cell_id and row['record_type']=='OUTCOME':outcomes.append((row,offset,following,hashlib.sha256(line.rstrip(b'\n')).hexdigest()))
    offset=following
retained=[r for r in outcomes if r[0]['cohort']=='retained'];conditioning=[r for r in outcomes if r[0]['cohort']=='conditioning']
control=json.loads((ROOT/'config/campaign.json').read_text())['blocks']['overhead'];assert len(retained)==control['retained']==3 and len(conditioning)>=control['conditioning']==2
assert len(outcomes)==len(retained)+len(conditioning) and len({r[0]['attempt_id'] for r in outcomes})==len(outcomes)
manifest=json.loads((ROOT/'evidence/build/manifest.json').read_bytes());identities=None;rows=[]
for row,begin,finish,raw_sha in outcomes:
    obs=row['observation'];q=row['qualification'];assert row['block']=='overhead' and row['invoke_function_error'] is None
    assert all(q[k] is True for k in ('query_correct','trace_complete','archive_complete','collector_s3_capture_complete','platform_join_complete','identity_complete','cleanup_success','benchmark_eligible')) and q['qualification_errors']==[]
    assert all(obs[k] is True for k in ('query_success','correctness_success','benchmark_eligible','trace_complete')) and obs['plan_parity_status']=='MATCH'
    base=ROOT/'evidence/attempts/overhead'/args.cell_id/row['attempt_id'];request=json.loads((base/'request.json').read_bytes());assert request['trace_enabled'] is False and request['expected_identities']==obs['identities']
    if identities is None:identities=obs['identities']
    assert identities==obs['identities'] and identities['build']==manifest['package_sha256'] and identities['telemetry']==manifest['telemetry_layer_sha256']
    audit=json.loads((base/'trace-audit.json').read_bytes());collector=json.loads((base/'collector-s3-audit.json').read_bytes())
    assert audit['complete'] is True and audit['errors']==[] and audit['events']==audit['unfinished_spans']==0 and audit['execution_mode']=='LOCAL_FULL_GET'
    assert collector['complete'] is True and collector['errors']==[] and not (base/'trace-auditor-receipt.json').exists()
    refs=[]
    for name in ('request.json','invoke-response.bin','invoke-metadata.json','artifact-index.json','trace-audit.json','collector-s3-audit.json','plan-comparison.json'):
        p=base/name;blob=p.read_bytes();refs.append({'path':str(p.relative_to(ROOT)),'bytes':len(blob),'sha256':hashlib.sha256(blob).hexdigest()})
    rows.append({'attempt_id':row['attempt_id'],'cohort':row['cohort'],'ledger_begin_offset':begin,'ledger_end_offset':finish,'raw_record_sha256_excluding_newline':raw_sha,'evidence_refs':refs})
proof={'status':'THREE_ACCEPTED_Q9_CONTROL_RETAINED_OBSERVATIONS_VERIFIED','observed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'cell_id':args.cell_id,'conditioning_count':len(conditioning),'retained_count':len(retained),'trace_enabled':False,'trace_events':0,'auditor_session_required':False,'source_freeze_sha256':hashlib.sha256((ROOT/'evidence/source/freeze.json').read_bytes()).hexdigest(),'build_manifest_sha256':hashlib.sha256((ROOT/'evidence/build/manifest.json').read_bytes()).hexdigest(),'identities':identities,'observations':rows,'last_target_outcome_offset':max(r[2] for r in outcomes),'campaign_gate_written':False,'full_campaign_complete':False,'query_invoked':False,'reserve_accessed':False}
with (CASE/(args.cell_id.lower()+'-retained-cohort-v1.json')).open('x') as stream:json.dump(proof,stream,indent=2,sort_keys=True);stream.write('\n')
print(json.dumps({k:proof[k] for k in ('status','cell_id','conditioning_count','retained_count','last_target_outcome_offset')}))
