"""Commit the study checkpoint and its evidence-backed update receipt."""
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
def git(*args, capture=False):
    return subprocess.run(['git', *args], cwd=root, check=True,
                          text=True, capture_output=capture)
assert git('branch', '--show-current', capture=True).stdout.strip() == 'codex/lambda-granular-v3-r10'
assert not git('diff', '--cached', '--name-only', capture=True).stdout.strip()
paths = [root / 'Q/update_study_worked_examples_v1.py', Path(__file__),
         root / 'Q/study-worked-examples-v1/result.json',
         root / 'Q/study-worked-examples-v1/prior-paragraph.html',
         root.parents[4] / 'reports/study-guide/edinburgh-study-guide.html',
         root.parent / 'ENGINEERING-JOURNAL.md']
for action in ('35250bfe83fb4d3db88a8067bb13d674', 'e3a5c972932a4462b13a75e577d4c801'):
    paths.extend((root / 'evidence/actions' / action).glob('*.json'))
assert all(p.is_file() and not p.is_symlink() for p in paths)
git('add', '-f', '--', *map(str, paths))
git('diff', '--cached', '--check', '--', '*.py', '*.json', '*.html')
git('commit', '-m', 'Update engineering study checkpoint with verified granular examples')
git('push', 'origin', 'codex/lambda-granular-v3-r10')
print(git('rev-parse', 'HEAD', capture=True).stdout.strip())
print(git('rev-list', '--left-right', '--count', 'HEAD...origin/codex/lambda-granular-v3-r10', capture=True).stdout.strip())
