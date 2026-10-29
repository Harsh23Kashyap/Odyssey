import sys
sys.dont_write_bytecode=True
from pathlib import Path
import importlib.util,json
h=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('calibration_original_session_scope',h/'reconcile_terminal_sessions.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
config=json.loads((m.ROOT/'config/campaign.json').read_bytes());plan=m.collect_plan(m.ROOT,config)
p=h/'scope-plan.pending.json'
with p.open('x') as f:json.dump({'status':'OFFLINE_SCOPE_PREFLIGHT_ONLY_FULL_SOURCE_PREFLIGHT_STILL_REQUIRED','plan':plan,'aws_calls':0,'ledger_writes':0},f,sort_keys=True,indent=2);f.write('\n')
print(json.dumps({'status':'OFFLINE_SCOPE_PREFLIGHT_ONLY','sessions':plan['session_ids'],'pending_worker_dispatch_ids':plan['pending_worker_dispatch_ids'],'job_counts':plan['job_counts'],'aws_calls':0,'ledger_writes':0}))
