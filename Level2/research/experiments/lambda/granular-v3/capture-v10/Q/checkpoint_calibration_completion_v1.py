"""Push the completed calibration gate and its honest journal checkpoint."""
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
def git(*args, capture=False):
    return subprocess.run(['git', *args], cwd=root, check=True, text=True, capture_output=capture)
assert git('branch', '--show-current', capture=True).stdout.strip() == 'codex/lambda-granular-v3-r10'
assert not git('diff', '--cached', '--name-only', capture=True).stdout.strip()
files = [Path(__file__), root.parent / 'ENGINEERING-JOURNAL.md', root / 'evidence/gates/calibration.json']
for name in ('record_calibration_53_attempt_hold_v1.py', 'record_calibration_capture_complete_v1.py'):
    files.append(root / 'Q' / name)
for name in ('calibration-53-attempt-storage-hold-v1', 'calibration-capture-complete-checkpoint-v1'):
    files.append(root / 'Q' / name / 'result.json')
for action in ('d9742833e8a847339b283bdcc2f9b9a0', 'a1db854ac9b245e09b3c1cdb0e927759',
               '3adb1972eb384b1eb9efb3c1bec45be6', '8ac410eff3ce48219b9c263d2667c636',
               'abc381d63e0f4921a7cddb31da3d7868'):
    files.extend((root / 'evidence/actions' / action).glob('*.json'))
assert all(p.is_file() and not p.is_symlink() and p.stat().st_size < 64 * 1024**2 for p in files)
git('add', '-f', '--', *map(str, files))
git('diff', '--cached', '--check', '--', '*.py', '*.json')
git('commit', '-m', 'Record completed calibration capture and retained exhausted-cell limitation')
git('push', 'origin', 'codex/lambda-granular-v3-r10')
print(git('rev-parse', 'HEAD', capture=True).stdout.strip())
print(git('rev-list', '--left-right', '--count', 'HEAD...origin/codex/lambda-granular-v3-r10', capture=True).stdout.strip())
