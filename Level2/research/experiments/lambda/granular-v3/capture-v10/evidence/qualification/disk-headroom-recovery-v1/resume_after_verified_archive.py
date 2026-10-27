"""Wait for the named archive process, then use unchanged readiness gates/limits."""
from pathlib import Path
import subprocess,sys,time,json,shutil,os
root=Path.cwd();folder=root/'evidence/qualification/disk-headroom-recovery-v1';summary=folder/'summary.json'
archive_pid=18007
while True:
 try:os.kill(archive_pid,0)
 except ProcessLookupError:break
 time.sleep(20)
if not summary.is_file():raise RuntimeError('ARCHIVE_DID_NOT_COMPLETE; no readiness launch')
result=json.loads(summary.read_text())
if shutil.disk_usage(root).free<48*1024**3:raise RuntimeError('DISK_HEADROOM_STILL_BELOW_APPROVED_FLOOR')
if (root/'evidence/control/stop-resumed.json').exists():raise RuntimeError('EXISTING_ACK; no second driver')
for rel in result['receipts']:
 receipt=json.loads((root/rel).read_text())
 if not receipt.get('full_get_and_reconstruction_verified') or not receipt.get('local_prune_completed_ns'):raise RuntimeError('INCOMPLETE_ARCHIVE_RECEIPT')
base=[sys.executable,'evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v4/run_bounded_readiness.py','--root','.', '--qualification-sha','47bdd9fda9adc15eef1ad3aa88e24603edc1f37d99cea976b21016016801041d']
subprocess.run(base+['--preflight'],check=True,cwd=root)
subprocess.run(base+['--apply'],check=True,cwd=root)
