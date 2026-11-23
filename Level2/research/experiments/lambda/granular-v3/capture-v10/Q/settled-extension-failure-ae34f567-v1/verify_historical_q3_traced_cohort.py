"""Verify a declared post-repair tracing-on cohort; never mark a campaign gate."""
from pathlib import Path
import argparse,datetime,hashlib,json
ROOT=Path(__file__).resolve().parents[2];CASE=Path(__file__).resolve().parent
parser=argparse.ArgumentParser();parser.add_argument('--end-offset',type=int,required=True);parser.add_argument('--preview',action='store_true');parser.add_argument('--cell-id',required=True,choices=['Q3-sf2-m10240-n1-on']);parser.add_argument('--start-offset',required=True,type=int);args=parser.parse_args()
start=args.start_offset;assert start==394399128;ledger=ROOT/'evidence/raw/overhead.jsonl';end=args.end_offset
assert start<end<=ledger.stat().st_size and end-start<=32*1024*1024
with ledger.open('rb') as stream:stream.seek(start);raw=stream.read(end-start)
assert len(raw)==end-start and raw.endswith(b'\n')
cell=args.cell_id;outcomes=[];offset=start
for line in raw.splitlines(keepends=True):
    row=json.loads(line);following=offset+len(line)
    if row.get('cell_id')==cell and row['record_type']=='OUTCOME':
        outcomes.append((row,offset,following,hashlib.sha256(line.rstrip(b'\n')).hexdigest()))
    offset=following
retained=[r for r in outcomes if r[0]['cohort']=='retained'];conditioning=[r for r in outcomes if r[0]['cohort']=='conditioning']
config=json.loads((ROOT/'config/campaign.json').read_bytes());control=config['blocks']['overhead']
assert len({r[0]['attempt_id'] for r in outcomes})==len(outcomes)
print(json.dumps({'cell_id':cell,'observed_conditioning':len(conditioning),'observed_retained':len(retained),'required_retained':control['retained'],'end_offset':end}),flush=True)
assert len(outcomes)==len(conditioning)+len(retained), 'UNREVIEWED_COHORT_KIND_IN_SCOPE'
if not args.preview:assert len(retained)==control['retained']==3 and len(conditioning)>=control['conditioning']==2
manifest=json.loads((ROOT/'evidence/build/manifest.json').read_bytes());rows=[];identities=None;sessions=set()
for row,begin,finish,raw_sha in conditioning+retained:
    obs=row['observation'];qualification=row['qualification']
    assert row['block']=='overhead' and row['invoke_function_error'] is None
    assert all(qualification[k] is True for k in ('query_correct','trace_complete','archive_complete','collector_s3_capture_complete','platform_join_complete','identity_complete','cleanup_success','benchmark_eligible'))
    assert qualification['qualification_errors']==[]
    assert all(obs[k] is True for k in ('query_success','correctness_success','benchmark_eligible','trace_complete')) and obs['plan_parity_status']=='MATCH'
    base=ROOT/'evidence/attempts/overhead'/cell/row['attempt_id'];request=json.loads((base/'request.json').read_bytes())
    assert request['trace_enabled'] is True and request['expected_identities']==obs['identities']
    if identities is None:identities=obs['identities']
    assert identities==obs['identities'] and identities['build']==manifest['package_sha256'] and identities['telemetry']==manifest['telemetry_layer_sha256']
    receipt=json.loads((base/'trace-auditor-receipt.json').read_bytes())
    assert receipt['byte_verification_complete'] is True and receipt['trace_integrity_status']=='COMPLETE';sessions.add(receipt['session_id'])
    refs=[]
    for name in ('request.json','invoke-response.bin','invoke-metadata.json','artifact-index.json','trace-auditor-receipt.json','plan-comparison.json'):
        p=base/name;blob=p.read_bytes();refs.append({'path':str(p.relative_to(ROOT)),'bytes':len(blob),'sha256':hashlib.sha256(blob).hexdigest()})
    rows.append({'attempt_id':row['attempt_id'],'cohort':row['cohort'],'ledger_begin_offset':begin,'ledger_end_offset':finish,'raw_record_sha256_excluding_newline':raw_sha,'evidence_refs':refs})
if args.preview:
    print(json.dumps({'status':'AVAILABLE_OUTCOME_IDENTITIES_AND_RECEIPTS_VERIFIED','outcomes':len(rows),'auditor_sessions':sorted(sessions)}));raise SystemExit(0)
proof={'status':'THREE_HISTORICAL_RETAINED_TRACING_ON_OBSERVATIONS_REVERIFIED','observed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'cell_id':cell,'trace_enabled':True,'conditioning_count':len(conditioning),'retained_count':len(retained),'source_freeze_identity_scope':'CURRENT_VERIFIER_NOT_ORIGINAL_CAPTURE_CONTROLLER','source_freeze_sha256':hashlib.sha256((ROOT/'evidence/source/freeze.json').read_bytes()).hexdigest(),'build_manifest_sha256':hashlib.sha256((ROOT/'evidence/build/manifest.json').read_bytes()).hexdigest(),'identities':identities,'observations':rows,'auditor_session_ids':sorted(sessions),'last_target_outcome_offset':max(r[2] for r in outcomes),'auditor_session_terminal_proven':False,'campaign_gate_written':False,'full_campaign_complete':False,'query_invoked':False,'reserve_accessed':False}
with (CASE/(cell.lower()+'-retained-cohort-v1.json')).open('x') as stream:json.dump(proof,stream,indent=2,sort_keys=True);stream.write('\n')
print(json.dumps({'status':proof['status'],'retained':len(retained),'auditor_sessions':sorted(sessions)}))
