"""Derive a planning scenario from declared unstarted blocks, never reserve results."""
from pathlib import Path
import json,hashlib,sys,datetime
ROOT=Path(__file__).resolve().parents[2];CASE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python'))
from controller import cells
from workloads import catalog
config=json.loads((ROOT/'config/campaign.json').read_bytes())
forecast_path=ROOT/'evidence/budget/launch-forecast.json';raw=forecast_path.read_bytes();forecast=json.loads(raw)
medians=forecast['historical_duration_scenario']['old_billed_median_seconds']
account=forecast['shared_attempt_accounting']
# Use only already published administrative counts; do not open any reserve ledger.
rows=[]
for block in ('auxiliary','discovery','confirmation','reserve'):
    assert account['blocks'][block]['dispatches']==0, 'BLOCK_ALREADY_STARTED:'+block
    control=config['blocks'][block];matrix=cells(config,block,catalog());attempts=control['conditioning']+control['retained'];seconds=0;fallback=0
    for cell in matrix:
        duration=medians.get(cell.get('base_cell_id',cell['cell_id']))
        if duration is None:duration=config['controls']['timeout_seconds'];fallback+=1
        seconds+=duration*attempts
    rows.append({'block':block,'cells':len(matrix),'planned_attempts_per_cell':attempts,'planned_attempts':len(matrix)*attempts,'verified_administrative_dispatch_count':account['blocks'][block]['dispatches'],'fallback_cell_count':fallback,'serial_invoke_hours':seconds/3600})
result={'status':'DECLARED_UNSTARTED_BLOCKS_HISTORICAL_INVOKE_SCENARIO_NOT_CALENDAR_ETA','derived_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'forecast_ref':{'path':str(forecast_path.relative_to(ROOT)),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)},'blocks':rows,'serial_invoke_hours_for_listed_blocks':sum(r['serial_invoke_hours'] for r in rows),'exclusions':['Remaining overhead capture','Engineering and qualification','Auditor sessions and archive transfer latency','Retries or failed attempts','Model fitting and freezing','Full archive closure, network-disabled replay, reporting and cleanup','Authentication and network pauses'],'limitations':['Old v2 medians are a planning anchor, not measured current R10 rates.','Unmatched auxiliary cells use the 900-second maximum, not measured durations.','This is not a completion percentage, calendar estimate, promised lower bound or full remaining-work forecast.'],'reserve_accessed':False,'query_invoked':False}
with (CASE/'remaining-serial-invocation-scenario-v2.json').open('x') as out:json.dump(result,out,indent=2,sort_keys=True);out.write('\n')
print(json.dumps({k:result[k] for k in ('status','blocks','serial_invoke_hours_for_listed_blocks','reserve_accessed')}))
