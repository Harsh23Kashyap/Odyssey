from pathlib import Path
import json,hashlib,datetime,ast,os
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');r=cap/'Q/recorder-backpressure-review-20261109-v1';out=r/'activation-v11/bridge-pin-correction-v3';out.mkdir(exist_ok=False)
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat();sha=lambda b:hashlib.sha256(b).hexdigest()
(out/'STARTED.json').write_text(json.dumps({'started_utc':now(),'purpose':'Rebind unchanged cap policy to exact successor bridge bytes; no cap or authorization change'},indent=2)+'\n')
p=cap/'python/readiness_cell_cap_extension.py';old=p.read_bytes();assert old==(r/'staged/python/readiness_cell_cap_extension.py').read_bytes();(out/'cap-before.py').write_bytes(old)
b=(cap/'python/runtime99_controller_bridge.py').read_bytes();oldpin='"python/runtime99_controller_bridge.py":{"bytes":32778,"sha256":"809263187e9acf91516414a0eaebbfcb89371c3b9125b93bac818fc5031cd775"}'
newpin='"python/runtime99_controller_bridge.py":{"bytes":'+str(len(b))+',"sha256":"'+sha(b)+'"}'
s=old.decode();assert s.count(oldpin)==1;s=s.replace(oldpin,newpin)
def body(s):
 t=ast.parse(s);t.body=[n for n in t.body if not(isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='TRI_EXPECTED_SOURCE_PINS' for x in n.targets))];return ast.dump(t,include_attributes=False)
assert body(s)==body(old.decode())
for p in [r/'staged/python/readiness_cell_cap_extension.py',p]:p.write_text(s)
(out/'result.json').write_text(json.dumps({'status':'EXACT_BRIDGE_SOURCE_PIN_UPDATED_NO_POLICY_CHANGE','finished_utc':now(),'old_cap_sha256':sha(old),'new_cap_sha256':sha(s.encode()),'bridge_sha256':sha(b),'bridge_bytes':len(b),'cap_policy_ast_unchanged':True,'query_invoked':False},indent=2)+'\n');print((out/'result.json').read_text())
