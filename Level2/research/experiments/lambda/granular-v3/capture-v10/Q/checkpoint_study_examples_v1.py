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
         root / 'Q/update_study_calibration_v3.py',
         root / 'Q/explain_calibration_exhausted_cell_v1.py',
         root / 'Q/calibration-exhausted-cell-explanation-v1/result.json',
         root / 'Q/study-worked-examples-v1/result.json',
         root / 'Q/study-worked-examples-v1/prior-paragraph.html',
         root.parents[4] / 'reports/study-guide/edinburgh-study-guide.html',
         root.parent / 'ENGINEERING-JOURNAL.md']
paths.extend(p for p in (root / 'Q/study-calibration-checkpoint-v3').iterdir() if p.is_file())
for action in ('35250bfe83fb4d3db88a8067bb13d674', 'e3a5c972932a4462b13a75e577d4c801',
               'e25cd4f3b8fd4f7f866d8e5d43c76b82', 'd5606f45e42f449087e979a042754d96',
               'f28c0b9068ba4e8fa9a2c9e2b0be8b60', '499e946715684bc9acd17ff555e4384d'):
    paths.extend((root / 'evidence/actions' / action).glob('*.json'))
assert all(p.is_file() and not p.is_symlink() for p in paths)
git('add', '-f', '--', *map(str, paths))
git('diff', '--cached', '--check', '--', '*.py', '*.json', '*.html')
git('commit', '-m', 'Explain calibration conditioning exhaustion and refresh engineering study checkpoint')
git('push', 'origin', 'codex/lambda-granular-v3-r10')
print(git('rev-parse', 'HEAD', capture=True).stdout.strip())
print(git('rev-list', '--left-right', '--count', 'HEAD...origin/codex/lambda-granular-v3-r10', capture=True).stdout.strip())
