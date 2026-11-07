"""Checkpoint only reviewed recovery source, metadata and journal updates."""
import re
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
def git(*arguments, capture=False):
    print('git', *arguments, flush=True)
    return subprocess.run(['git', *arguments], cwd=root, check=True,
                          capture_output=capture, text=capture)

assert git('branch', '--show-current', capture=True).stdout.strip() == 'codex/lambda-granular-v3-r10'
assert not git('diff', '--cached', '--name-only', capture=True).stdout.strip(), 'OTHER_STAGED_CHANGES'
files = []
scripts = ['record_maintenance_v1.py', 'release_verified_numpy_encoding_v1.py',
           'append_verified_recovery_state_v1.py', 'uv_stale_extraction_recovery_v1.py',
           'issue_uv_temp_recovery_review_v1.py', 'issue_uv_temp_recovery_review_v2.py',
           'strengthen_uv_temp_recovery_v1.py', 'prepare_historical_trace_cow_pilot_v1.py',
           'prepare_d0a_response_reconciliation_v1.py', 'check_calibration_storage_hold_v1.py',
           'append_calibration_storage_checkpoint_v1.py', 'update_study_calibration_checkpoint_v1.py',
           'update_current_recovery_status_v1.py', 'update_authenticated_recovery_checkpoint_v1.py',
           'checkpoint_storage_recovery_v2.py']
files += [root / 'Q' / name for name in scripts]
directories = ['uv-stale-extraction-recovery-v1', 'historical-trace-cow-pilot-v1',
               'numpy-encoding-cache-release-v1', 'action-snapshot-cow-pilot-v1',
               'current-recovery-status-v1', 'authenticated-recovery-checkpoint-v1',
               'study-calibration-checkpoint-v1',
               'controller-numpy-closure-v2/preservation-v2-final/runs',
               'readiness-native-runtime-bridge-fix-v1/root-issued-v1',
               'readiness-native-runtime-bridge-fix-v1/root-installation-v1']
for directory in directories:
    base = root / 'Q' / directory
    if base.exists():
        files += [path for path in base.rglob('*') if path.is_file() and path.suffix in ('.py', '.json', '.txt', '.html')]
epoch = root / 'evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1'
files += [epoch / name for name in ('candidate.json', 'root-review-v1.json', 'activation-v1.json')]
files += [root / 'evidence/gates/readiness.json', root.parent / 'ENGINEERING-JOURNAL.md',
          root.parents[4] / 'reports/study-guide/edinburgh-study-guide.html']
for action in ('b1470431765e45eda78a46406ac29f4f', 'ac2ec43e09e54dd899c9df0fa508daa3',
               'f75a6dfee8764e1c8968565032e9c63d', 'a661689df04349a3ace8297fb41ab188',
               '5c13e66e09164cbdb7902f22034a2179', '46829eaa40b24035adab0fccbb0aa93f',
               '8a4160de063f4ca7b50fd159d928c89d'):
    files += list((root / 'evidence/actions' / action).glob('*.json'))
files = sorted({path.resolve() for path in files if path.is_file()})
secret = re.compile(rb'(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|xoxb-[A-Za-z0-9-]{20,})')
for path in files:
    assert path.stat().st_size <= 64 * 1024**2 and not path.is_symlink()
    assert not secret.search(path.read_bytes()), 'LITERAL_SECRET_PATTERN'
git('add', '-f', '--', *map(str, files))
git('diff', '--cached', '--check', '--', '*.py', '*.json', '*.html')
git('diff', '--cached', '--stat')
git('-c', 'core.editor=true', 'commit', '-m', 'Record verified archive recovery and restore controller headroom')
git('push', 'origin', 'codex/lambda-granular-v3-r10')
print('HEAD', git('rev-parse', 'HEAD', capture=True).stdout.strip())
print('DIVERGENCE', git('rev-list', '--left-right', '--count', 'HEAD...origin/codex/lambda-granular-v3-r10', capture=True).stdout.strip())
