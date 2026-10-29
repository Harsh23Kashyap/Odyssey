from pathlib import Path
import json,sys,hashlib
r=Path.cwd();sys.path.insert(0,str(r/'python'));import controller
assert hashlib.sha256((r/'python/controller.py').read_bytes()).hexdigest()=='848ed0823887cc01799d8091b61b404d24ac5d997205b966bd12d3025a4af912'
cfg=json.loads((r/'config/campaign.json').read_bytes());order=json.loads((r/'evidence/orders/calibration.json').read_bytes());rows=controller.read_records(r/'evidence/raw/calibration.jsonl')
assert {v.get('block') for v in rows}=={'calibration'}
states=controller.cell_terminal_states(cfg['blocks']['calibration'],order,rows)
print(json.dumps({'scope':'CURRENT_CALIBRATION_CELLS_NOT_TOTAL_PROJECT_COMPLETION','cells':len(states),'complete_cells':sum(v['terminal_status']=='COMPLETE' for v in states.values()),'retained_warm_observations':sum(len(v['retained']) if isinstance(v['retained'],list) else v['retained'] for v in states.values()),'attempts':sum(v['attempts'] for v in states.values()),'complete_cell_ids':[k for k,v in states.items() if v['terminal_status']=='COMPLETE']},sort_keys=True))
