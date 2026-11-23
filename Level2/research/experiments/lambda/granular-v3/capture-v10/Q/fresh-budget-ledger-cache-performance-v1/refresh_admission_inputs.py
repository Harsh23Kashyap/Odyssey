"""Run normal admission checks sequentially; never dispatch or deploy."""
from pathlib import Path
import json,subprocess,sys,datetime
ROOT=Path(__file__).resolve().parents[2];CASE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python'))
from campaign import require_gate
for command in ('forecast','input-heads','inputs','operator-mapping'):
    log=CASE/(command+'-v2.log')
    print(json.dumps({'status':'STARTING','command':command,'utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}),flush=True)
    if not log.exists():
        with log.open('x') as output:
            subprocess.run([sys.executable,'python/campaign.py',command],cwd=ROOT,stdout=output,stderr=subprocess.STDOUT,check=True)
    result=json.loads(log.read_text())
    if result['status'] not in ('SUCCEEDED','ALREADY_COMPLETED_AND_VERIFIED'):raise RuntimeError('ADMISSION_CHECK_FAILED:'+command)
    gate=require_gate(ROOT,command)
    print(json.dumps({'status':'VERIFIED','command':command,'receipt_path':gate['receipt_path']}),flush=True)
print(json.dumps({'status':'NORMAL_ADMISSION_INPUT_CHECKS_FINISHED','query_invoked':False,'deployed':False}),flush=True)
