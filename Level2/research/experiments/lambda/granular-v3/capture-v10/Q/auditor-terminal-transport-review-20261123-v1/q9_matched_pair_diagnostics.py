"""Run existing diagnostics on one verified matched cell; no qualification gate."""
from pathlib import Path
import datetime,hashlib,json,sys
ROOT=Path(__file__).resolve().parents[2];CASE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python'))
import qualification
from application_timing import CONTRACT
assert Path(qualification.__file__).resolve()==ROOT/'python/qualification.py'
cell='Q9-sf2-m6144-n2';proofs=[];expected=set()
for treatment in ('off','on'):
    p=CASE/(cell+'-'+treatment+'-retained-cohort-v1.json');blob=p.read_bytes();proof=json.loads(blob);assert proof['retained_count']==3
    expected.update(r['attempt_id'] for r in proof['observations']);proofs.append({'path':str(p.relative_to(ROOT)),'bytes':len(blob),'sha256':hashlib.sha256(blob).hexdigest()})
start=840429566;end=859542557
with (ROOT/'evidence/raw/overhead.jsonl').open('rb') as stream:stream.seek(start);raw=stream.read(end-start)
assert len(raw)==end-start and raw.endswith(b'\n')
records=[row for line in raw.splitlines() if (row:=json.loads(line)).get('record_type')=='OUTCOME' and row.get('cell_id') in {cell+'-on',cell+'-off'}]
assert {r['attempt_id'] for r in records}==expected and len(records)==len(expected)
diagnostics=qualification.full_overhead_diagnostics(ROOT,records)
assert len(diagnostics['cells'])==1 and diagnostics['cells'][0]['on_off_plan_parity']=='MATCH'
pairs=[]
for row in diagnostics['attempts']:
    if row['cohort']=='retained' and row['eligible']:
        assert row['scope']['handler_timing_boundary']==CONTRACT
        value=row['values']['handler_ns'];assert type(value) is int and value>0
        pairs.append({'cell_id':cell,'treatment':row['treatment'],'handler_total_ns':value})
assert len(pairs)==6
report=qualification.overhead_report(pairs,json.loads((ROOT/'config/campaign.json').read_bytes()))
assert report['paired_cells']==1 and report['overhead_is_a_rejection_gate'] is False
result={'status':'ONE_MATCHED_CELL_DIAGNOSTIC_NOT_CAMPAIGN_QUALIFICATION','created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'cell_id':cell,'expected_full_campaign_base_cells':160,'covered_base_cells':1,'retained_counts':{'off':3,'on':3},'cohort_proof_refs':proofs,'diagnostics':diagnostics,'incremental_detailed_event_overhead':report,'original_full_matched_comparison_satisfied':False,'campaign_gate_written':False,'full_campaign_complete':False,'query_invoked':False,'reserve_accessed':False}
with (CASE/'q9-sf2-m6144-n2-matched-diagnostics-v1.json').open('x') as stream:json.dump(result,stream,indent=2,sort_keys=True,allow_nan=False);stream.write('\n')
print(json.dumps({'status':result['status'],'cell_id':cell,'on_off_plan_parity':diagnostics['cells'][0]['on_off_plan_parity'],'handler_metrics':diagnostics['cells'][0]['metrics']['handler_ns'],'median_incremental_detailed_event_overhead_fraction':report['median_overhead_fraction'],'overhead_is_a_rejection_gate':False}))
