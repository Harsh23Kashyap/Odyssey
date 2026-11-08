"""Push reviewed worked examples without raw trace payloads."""
import re
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
def git(*args, capture=False):
    return subprocess.run(['git', *args], cwd=root, check=True, text=True,
                          capture_output=capture)

assert git('branch', '--show-current', capture=True).stdout.strip() == 'codex/lambda-granular-v3-r10'
assert not git('diff', '--cached', '--name-only', capture=True).stdout.strip()
files = [root.parent / 'ENGINEERING-JOURNAL.md']
for name in ('append_worked_invocations_v1.py', 'append_verified_parquet_page_v1.py',
             'audit_post_calibration_gates_v1.py', 'checkpoint_worked_examples_v1.py',
             'post-calibration-gate-audit-v1.json'):
    path = root / 'Q' / name
    if path.is_file(): files.append(path)
for name in ('calibration-invocation-brief-v1', 'parquet-codec-example-v1'):
    for path in (root / 'Q' / name).rglob('*'):
        if path.is_file() and path.suffix in ('.json', '.md', '.py'):
            assert path.stat().st_size < 8 * 1024**2
            files.append(path)
for action in ('f4b8ed730a3746ffb64f144375462710', '0058bb7b1b114f959d235f17f4c0c0b0',
               '62b4c316f5204eab85627c4291cf68d4', '67eaaaa4d9c44250a746b2916ad699da'):
    files.extend((root / 'evidence/actions' / action).glob('*.json'))
secret = re.compile(rb'(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|xoxb-[A-Za-z0-9-]{20,})')
for path in files:
    assert not path.is_symlink() and not secret.search(path.read_bytes())
git('add', '-f', '--', *map(str, sorted(set(files))))
git('diff', '--cached', '--check', '--', '*.py', '*.json')
git('diff', '--cached', '--stat')
git('commit', '-m', 'Preserve source-bound invocation join and Parquet page examples')
git('push', 'origin', 'codex/lambda-granular-v3-r10')
print(git('rev-parse', 'HEAD', capture=True).stdout.strip())
print(git('rev-list', '--left-right', '--count', 'HEAD...origin/codex/lambda-granular-v3-r10', capture=True).stdout.strip())
