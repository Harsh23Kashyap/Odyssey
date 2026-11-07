"""Stage the completed source-closure checkpoint; exclude raw archives and binaries."""
import json
import re
import subprocess
from pathlib import Path

cap = Path.cwd()
repo = cap.parents[5]
assert subprocess.check_output(['git','branch','--show-current'],cwd=repo,text=True).strip() == 'codex/lambda-granular-v3-r10'
dirs = [
 'Q/readiness-input-cache-release-v1',
 'Q/runtime99-source-delta-v1/package-v8-candidate',
 'Q/runtime99-source-delta-v1/package-v8-preservation-candidate',
 'Q/runtime99-v8-controller-transition-v1/graph-issuer',
 'Q/source-closure-status-checkpoint-v1',
 'Q/controller-runtime-v1',
]
files = []
for rel in dirs:
    for p in (cap/rel).rglob('*'):
        if p.is_file() and not p.is_symlink() and '__pycache__' not in p.parts and p.suffix in ('.py','.json','.jsonl','.html','.txt'):
            files.append(p)
descriptor = json.loads((cap/'Q/runtime99-v8-controller-transition-v1/graph-issuer/candidate-pack-v2/pack-descriptor-v1.json').read_bytes())
for row in descriptor['planned_targets'].values():
    p = (cap/row['path']).resolve()
    assert p.is_relative_to(cap)
    files.append(p)
files += [cap/'Q/prepare_controller_runtime_v1.py',cap/'Q/update_source_closure_checkpoint_v1.py',Path(__file__).resolve(),
          cap.parent/'ENGINEERING-JOURNAL.md',repo/'Level2/reports/study-guide/edinburgh-study-guide.html']
for gate in ('forecast','inputs','input-heads','deploy'):
    files.append(cap/f'evidence/gates/{gate}.json')
files.append(cap/'evidence/budget/launch-forecast.json')
pattern = re.compile(rb'(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{15,}|X-Amz-Signature=[A-Fa-f0-9]{32,}|X-Amz-Security-Token=[A-Za-z0-9%+/]{20,})')
files = sorted(set(files))
for p in files:
    assert p.is_file() and not p.is_symlink() and p.stat().st_size < 50*1024*1024, str(p)
    assert not pattern.search(p.read_bytes()), 'SECRET_PATTERN:'+str(p)
paths = [str(p.relative_to(repo)) for p in files]
existing = set(subprocess.check_output(['git','diff','--cached','--name-only'],cwd=repo,text=True).splitlines())
assert existing.issubset(set(paths)), 'UNRELATED_STAGED_CHANGE'
# These exact small control receipts are intentionally included even though the
# broad evidence directory is ignored. Archives and binaries cannot enter files.
subprocess.run(['git','add','-f','--',*paths],cwd=repo,check=True)
historical_block = str((cap/'Q/source-closure-status-checkpoint-v1/prior-current-state-block.txt').relative_to(repo))
subprocess.run(['git','diff','--cached','--check','--','.',':(exclude)'+historical_block],cwd=repo,check=True)
print(json.dumps({'status':'VERIFIED_SOURCE_CLOSURE_CHECKPOINT_STAGED','file_count':len(files),'raw_archives_or_binaries_staged':False}))
