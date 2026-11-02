import json,subprocess,sys,hashlib
from pathlib import Path
root=Path.cwd().resolve()
for command in ('freeze-source','build'):
 r=subprocess.run([sys.executable,'-B','python/campaign.py',command])
 if r.returncode:raise SystemExit(r.returncode)
manifest=json.loads((root/'evidence/build/manifest.json').read_text())
freeze_hash=hashlib.sha256((root/'evidence/source/freeze.json').read_bytes()).hexdigest()
assert manifest['source_freeze_sha256']==freeze_hash
assert freeze_hash!='03ce4d2a44da9deacdf8cd571a3658bcfddbd048f5ce1e9b3a5c1ca77835ab25'
assert manifest.get('build_mode')!='REUSED_IDENTICAL_FROZEN_WORKER_BINARIES'
print('NEW_REPAIRED_SOURCE_RELEASE_MANIFEST_CONFIRMED',freeze_hash,manifest.get('build_mode'))
