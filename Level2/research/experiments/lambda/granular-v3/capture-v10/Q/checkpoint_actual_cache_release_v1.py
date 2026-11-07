"""Stage only reviewed cache-release records and the phase documentation."""
import json
import re
import subprocess
from pathlib import Path

cap = Path.cwd()
repo = cap.parents[5]
assert subprocess.check_output(['git','branch','--show-current'], cwd=repo, text=True).strip() == 'codex/lambda-granular-v3-r10'
assert subprocess.check_output(['git','remote','get-url','origin'], cwd=repo, text=True).strip() == 'https://github.com/Harsh23Kashyap/Odyssey.git'
assert not subprocess.check_output(['git','diff','--cached','--name-only'], cwd=repo, text=True).strip()
base = cap/'Q/historical-inactive-artifact-preservation-v5/release-v1'
files = sorted(base.glob('*.py')) + sorted(base.glob('*.json')) + sorted((base/'run-v1').glob('*.json')) + sorted((base/'run-v1').glob('*.jsonl'))
hosted = cap/'Q/hosted-exact-archive-readback-v3/hosted-run-42399195767'
files += sorted(hosted.glob('*.json'))
files += [cap/'Q/hosted-exact-archive-readback-v3/download_and_verify_run_v1.py',
          cap/'Q/update_study_storage_checkpoint_v2.py',
          cap/'Q/study-storage-checkpoint-v2/before.html', cap/'Q/study-storage-checkpoint-v2/after.html',
          cap.parent/'ENGINEERING-JOURNAL.md', repo/'Level2/reports/study-guide/edinburgh-study-guide.html', Path(__file__).resolve()]
files = sorted(set(files))
pattern = re.compile(rb'(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{15,}|X-Amz-Signature=[A-Fa-f0-9]{32,}|X-Amz-Security-Token=[A-Za-z0-9%+/]{20,})')
for path in files:
    assert path.is_file() and not path.is_symlink(), str(path)
    assert path.stat().st_size < 50*1024*1024, str(path)
    assert not pattern.search(path.read_bytes()), 'SECRET_PATTERN:'+str(path)
paths = [str(path.relative_to(repo)) for path in files]
subprocess.run(['git','add','--',*paths], cwd=repo, check=True)
subprocess.run(['git','diff','--cached','--check'], cwd=repo, check=True)
print(json.dumps({'status':'SCOPED_CACHE_RELEASE_CHECKPOINT_STAGED','file_count':len(files),'paths':paths}))
