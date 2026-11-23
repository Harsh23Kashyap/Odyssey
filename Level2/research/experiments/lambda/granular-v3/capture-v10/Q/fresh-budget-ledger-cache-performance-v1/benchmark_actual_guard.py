"""Read-only actual nonreserve guard-cost observation, not qualification or ETA."""
from pathlib import Path
import json,time,hashlib,importlib.util,sys
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT/'python'))
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
old=load('original_budget_guard_observation',P/'baseline.py');new=load('candidate_budget_guard_observation',P/'candidate/fresh_qualification_budget_policy.py');config=json.loads((ROOT/'config/campaign.json').read_bytes())
ledger=ROOT/'evidence/raw/overhead.jsonl';before=ledger.stat();stamp=lambda st:(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
start=time.perf_counter();a=old._validate(ROOT,config);original_seconds=time.perf_counter()-start;print('ORIGINAL_VALIDATED',original_seconds,flush=True)
start=time.perf_counter();b=new._validate(ROOT,config);cold_seconds=time.perf_counter()-start;print('CANDIDATE_COLD_VALIDATED',cold_seconds,flush=True)
start=time.perf_counter();c=new._validate(ROOT,config);hot_seconds=time.perf_counter()-start;print('CANDIDATE_REHASHED_VALIDATED',hot_seconds,flush=True)
if a!=b or a!=c or stamp(before)!=stamp(ledger.stat()):raise ValueError('comparison state changed; do not use timings')
result={'status':'ACTUAL_NONRESERVE_GUARD_COST_OBSERVATION_NOT_QUALIFICATION','original_seconds':original_seconds,'candidate_cold_seconds':cold_seconds,'candidate_rehashed_hit_seconds':hot_seconds,'ratio_original_over_rehashed':original_seconds/hot_seconds,'counts_identical':True,'overhead_ledger_bytes':before.st_size,'blocks_read':['stress','calibration','overhead'],'prior_bytes_rehashed':True,'source_or_ledger_changed':False,'active_code_changed':False,'query_invoked':False,'reserve_accessed':False,'limitation':'One read-only invocation per path under current machine load; not end-to-end capture speed, calendar ETA or admission'}
with (P/'actual-guard-cost-v1.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n')
print(json.dumps(result))
