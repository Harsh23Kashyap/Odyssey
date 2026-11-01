import subprocess,sys,json,hashlib
from pathlib import Path
root=Path(__file__).resolve().parents[4]
tool=root/'evidence/qualification/calibration-epoch-zero-dispatch-renewal-v4/renew_zero.py'
r=subprocess.run([sys.executable,'-B',str(tool),'--prepare-pins'],cwd=root,capture_output=True,check=True)
d=json.loads(r.stdout);assert d['status']=='PREPARED_EXACT_SPLIT_CONTEXT_NOT_GATE_ADMISSION'
p=Path(__file__).with_name('pins.json');p.open('xb').write(r.stdout)
print(json.dumps({'path':str(p.relative_to(root)),'bytes':len(r.stdout),'sha256':hashlib.sha256(r.stdout).hexdigest()}))
