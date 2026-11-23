"""Synthetic parsing-cost comparison, never a campaign timing or qualification."""
from pathlib import Path
import json,hashlib,tempfile,time,statistics,importlib.util,sys
P=Path(__file__).resolve().parent;CAP=P.parents[1];sys.path.insert(0,str(CAP/'python'))
spec=importlib.util.spec_from_file_location('inactive_budget_cache_benchmark',P/'candidate/fresh_qualification_budget_policy.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
with tempfile.TemporaryDirectory() as directory:
 root=Path(directory).resolve();path=root/'evidence/raw/calibration.jsonl';path.parent.mkdir(parents=True);rows=[]
 for i in range(400):
  rows.append({'block':'calibration','record_type':'DISPATCH','attempt_id':str(i),'cell_id':'c1','request_path':'synthetic','request_sha256':'a'*64})
  rows.append({'block':'calibration','record_type':'OUTCOME','attempt_id':str(i),'cell_id':'c1','observation':{'operators':{str(j):{'timing':[j,j+1,j+2,j+3],'label':'synthetic operator'} for j in range(96)}}})
 raw=b''.join((json.dumps(r,sort_keys=True)+'\n').encode() for r in rows);path.write_bytes(raw);desc={'ledger_path':'evidence/raw/calibration.jsonl','baseline_prefix_bytes':len(raw),'baseline_prefix_sha256':hashlib.sha256(raw).hexdigest(),'baseline_row_count':800,'baseline_dispatch_count':400,'baseline_dispatches_by_cell':{'c1':400},'approved_cells':[],'additional_per_cell':0,'block_local_cap':500}
 baseline=[];cached=[];m._scan_ledger(root,'calibration',desc,{'c1'})
 for _ in range(5):
  start=time.perf_counter();old=m._scan_ledger_uncached(root,'calibration',desc,{'c1'});baseline.append(time.perf_counter()-start)
  start=time.perf_counter();new=m._scan_ledger(root,'calibration',desc,{'c1'});cached.append(time.perf_counter()-start)
  if old!=new:raise ValueError('state mismatch')
 result={'status':'SYNTHETIC_CACHE_COST_COMPARISON_NOT_QUALIFICATION','ledger_bytes':len(raw),'rows':len(rows),'cold_original_seconds':baseline,'rehashed_cache_hit_seconds':cached,'median_original_seconds':statistics.median(baseline),'median_rehashed_hit_seconds':statistics.median(cached),'median_ratio_original_over_cached':statistics.median(baseline)/statistics.median(cached),'identical_accounting_states':True,'prior_bytes_rehashed_each_call':True,'campaign_data_read':False,'query_invoked':False,'reserve_accessed':False,'limitation':'Synthetic nested-metric ledger and hot filesystem cache; not an estimate of real campaign wall time or end-to-end speedup'}
 with (P/'synthetic-benchmark-v1.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n')
 print(json.dumps(result))
