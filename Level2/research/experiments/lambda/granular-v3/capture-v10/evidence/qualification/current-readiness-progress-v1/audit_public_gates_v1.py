"""Read-only gate audit, excluding confirmation/reserve evidence entirely."""
from pathlib import Path
import json,sys,datetime
root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'python'))
import campaign
from actions import atomic_create_json
rows=[]
for name in ['verify-local','freeze-source','build','deploy','readiness','stress','calibration','overhead','qualification','auxiliary','discovery','operator-mapping','freeze']:
 try:
  gate=campaign.require_gate(root,name);rows.append({'name':name,'require_gate':'ACCEPTED','receipt_path':gate['receipt_path'],'scope_note':'Gate integrity/input match only; cohort and remaining runtime admission still apply'})
 except (ValueError,RuntimeError,FileNotFoundError,KeyError)as e:
  rows.append({'name':name,'require_gate':'REFUSED','reason':str(e)[:500]})
d={'schema':'current-public-gate-audit-v1','audited_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'gates':rows,'scientific_queries_invoked':0,'confirmation_or_reserve_evidence_opened':False,'whole_project_completion_percent':None,'gate_file_presence_is_not_completion':True}
p=Path(__file__).parent/'public-gates-audit-v1.json';atomic_create_json(p,d);print(json.dumps(d,sort_keys=True))
