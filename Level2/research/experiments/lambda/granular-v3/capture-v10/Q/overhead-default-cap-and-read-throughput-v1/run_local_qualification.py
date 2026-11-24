from pathlib import Path
import subprocess,sys,json
root=Path(__file__).resolve().parents[2];case=Path(__file__).resolve().parent
for operation in ['prepare','references','verify-local']:
 command=[sys.executable,'python/campaign.py',operation]
 print(json.dumps({'state':'RUNNING','argv':command}),flush=True)
 with (case/(operation+'-v1.log')).open('xb') as out:
  subprocess.run(command,cwd=root,stdout=out,stderr=subprocess.STDOUT,check=True)
 print(json.dumps({'state':'SUCCEEDED','operation':operation}),flush=True)
