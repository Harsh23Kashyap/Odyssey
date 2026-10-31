"""Read-only actual calibration compatibility, synthetic activation; not admission."""
import hashlib,json,sys,time
from pathlib import Path
H=Path(__file__).resolve().parent;ROOT=H.parents[2]
sys.path.insert(0,str(ROOT/'evidence/qualification/frozen-native-module-capsule-candidate-v2'))
from test_capsule import NativeCapsule
paths=['config/campaign.json','evidence/orders/calibration.json','evidence/raw/calibration.jsonl']
raw={p:(ROOT/p).read_bytes()for p in paths}
refs=[{'path':p,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}for p,b in raw.items()]
config=json.loads(raw[paths[0]]);order=json.loads(raw[paths[1]]);expected=[json.loads(x)for x in raw[paths[2]].splitlines()if x]
start=time.time_ns();cells=[]
with NativeCapsule().fixture()as(c,temp):
 parsed=c.call('controller','read_records_from_bytes',raw[paths[2]])
 assert parsed==expected,'NATIVE_LEDGER_PARSER_PARITY'
 for cell in order:
  cid=cell['cell_id'];selected=[r for r in parsed if r.get('cell_id')==cid]
  try:result={'decision':c.can_dispatch(config['blocks']['calibration'],selected,cell_id=cid)}
  except RuntimeError as e:result={'refusal':str(e)}
  cells.append({'cell_id':cid,'records':len(selected),**result})
for p,b in raw.items():assert(ROOT/p).read_bytes()==b,'INPUT_CHANGED_DURING_PROBE'
record={'scope':'ACTUAL_CALIBRATION_RECORD_COMPATIBILITY_WITH_SYNTHETIC_TEMP_ACTIVATION_NOT_NATIVE_ADMISSION','started_ns':start,'ended_ns':time.time_ns(),'inputs':refs,'records':len(parsed),'parser_exact_parity':True,'cell_evaluations':cells,'limitations':['Uses broad native CellState only, not epoch cohort eligibility or approved per-cell overrides','Decisions are diagnostic and must never authorize dispatch','Full static native source proof and production activation not executed'],'actual_root_lock':False,'cloud_calls':False,'reserve_access':False,'active_source_changed':False}
(H/'result.json').write_text(json.dumps(record,indent=2)+'\n');print(json.dumps({k:v for k,v in record.items()if k!='cell_evaluations'},indent=2))
