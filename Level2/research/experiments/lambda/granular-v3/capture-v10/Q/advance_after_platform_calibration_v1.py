"""One-shot gated continuation; never retries a missing or failed action."""
import hashlib,json,subprocess,sys,time,os
from pathlib import Path
root=Path(__file__).resolve().parents[1]
out=root/'Q/platform-calibration-to-overhead-v1';out.mkdir(exist_ok=False)
def write(name,value):
 with (out/name).open('x') as f:json.dump(value,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
source=root/'python/campaign.py'
expected='3e65a33fa6f0d8795ae8c1909d1ae5764afbf10bd3c1061edb3b671f59a9ba7a'
assert hashlib.sha256(source.read_bytes()).hexdigest()==expected
terminal=root/'evidence/actions/0b3ad9abf7764ea68ed1ed5244287928/terminal.json'
write('started.json',{'status':'WAITING_FOR_EXACT_PLATFORM_CALIBRATION_TERMINAL','action_id':'0b3ad9abf7764ea68ed1ed5244287928','backend_source_sha256':expected,'next_argv':[sys.executable,'-B','python/campaign.py','overhead'],'started_utc_ns':time.time_ns(),'max_wait_seconds':7200,'max_child_launches':1})
deadline=time.monotonic()+7200
while not terminal.is_file():
 if time.monotonic()>deadline:raise RuntimeError('PLATFORM_CALIBRATION_WAIT_EXPIRED_NO_CHILD_LAUNCHED')
 time.sleep(10)
raw=terminal.read_bytes();v=json.loads(raw)
assert v.get('action_id')=='0b3ad9abf7764ea68ed1ed5244287928' and v.get('status')=='SUCCEEDED' and v.get('operation')=='platform'
assert v['result'].get('platform_gate_eligible') is True,'PLATFORM_CALIBRATION_NOT_ELIGIBLE_NO_CHILD_LAUNCHED'
assert hashlib.sha256(source.read_bytes()).hexdigest()==expected
sys.path.insert(0,str(root/'python'))
import importlib.util
spec=importlib.util.spec_from_file_location('_continuation_frozen_campaign',source);backend=importlib.util.module_from_spec(spec);spec.loader.exec_module(backend)
backend.require_gate(root,'platform-calibration')
write('admission.json',{'platform_terminal_sha256':hashlib.sha256(raw).hexdigest(),'gate_verified':'platform-calibration','backend_source_sha256':expected,'child_launch_count':1,'utc_ns':time.time_ns()})
code=subprocess.run([sys.executable,'-B','python/campaign.py','overhead'],cwd=root,check=False).returncode
write('child-terminal.json',{'exit_code':code,'completed_utc_ns':time.time_ns(),'retry_performed':False})
if code:raise SystemExit(code)
backend.require_gate(root,'overhead')
write('result.json',{'status':'OVERHEAD_CHILD_TERMINATED_AND_GATE_VERIFIED','completed_utc_ns':time.time_ns(),'retry_performed':False})
print('OVERHEAD_CHILD_TERMINATED_AND_GATE_VERIFIED',flush=True)
