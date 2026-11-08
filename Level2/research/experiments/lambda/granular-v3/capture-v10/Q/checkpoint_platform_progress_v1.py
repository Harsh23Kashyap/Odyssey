"""Push verified platform/stress milestones and bounded recovery evidence."""
import re
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
def git(*args, capture=False):
    return subprocess.run(['git', *args], cwd=root, check=True, text=True, capture_output=capture)
assert git('branch', '--show-current', capture=True).stdout.strip() == 'codex/lambda-granular-v3-r10'
assert not git('diff', '--cached', '--name-only', capture=True).stdout.strip()
files = [Path(__file__), root.parent / 'ENGINEERING-JOURNAL.md',
         root.parents[4] / 'reports/study-guide/edinburgh-study-guide.html',
         root / 'evidence/gates/platform-readiness.json', root / 'evidence/gates/stress.json']
for name in ('update_study_platform_readiness_v1.py', 'update_study_platform_readiness_v2.py',
             'list_platform_status_bounded_v1.py', 'correct_platform_status_eta_v1.py',
             'clone_historical_vendor_pilot_v1.py', 'record_diagnostic_archive_retention_v1.py',
             'verify_candidate_diagnostic_archive_remote_v1.py',
             'verify_candidate_diagnostic_archive_remote_v2.py',
             'verify_candidate_diagnostic_archive_remote_v3.py'):
    files.append(root / 'Q' / name)
for name in ('study-platform-readiness-checkpoint-v2', 'platform-status-prefix-list-v1',
             'platform-status-eta-correction-v1', 'historical-vendor-cow-pilot-v1',
             'candidate-diagnostic-remote-verification-v1', 'candidate-diagnostic-remote-verification-v2',
             'candidate-diagnostic-remote-verification-v3', 'diagnostic-archive-retention-decision-v1'):
    files.extend(p for p in (root / 'Q' / name).rglob('*') if p.is_file() and p.suffix in ('.json', '.jsonl', '.html', '.md', '.py'))
for action in ('41c6ca26a5274c67b0ee37693877a25d', 'fa03444cc6f94e298a5df88763b06283',
               '2745d23e052b4c558923e403dd8365bf', '3b12ab937a8e45b28cfdabcfd5251a65',
               'b20767b6145540c79f44db9e981d4b29', '1343ece7a2474efaa490531c5a0590bc',
               '85966f2d545f4a158139b2f47814138c', 'bbb77e54796a4e44a0b11b6084979ad2',
               '86568e4323c34c0fa270066f85425fdc', 'e524c10d58704954aad4ca9bcd8ab858',
               'bfd2a0b9361049ef9196b2c19d79c1b1', '95374732566740bbb1305acc1b0e1bf8'):
    files.extend((root / 'evidence/actions' / action).glob('*.json'))
secret = re.compile(rb'(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|xoxb-[A-Za-z0-9-]{20,})')
for p in files:
    assert p.is_file() and not p.is_symlink() and p.stat().st_size < 64 * 1024**2
    assert not secret.search(p.read_bytes())
git('add', '-f', '--', *map(str, sorted(set(files))))
git('diff', '--cached', '--check', '--', '*.py', '*.json', '*.jsonl', '*.html')
git('commit', '-m', 'Preserve platform readiness and stress gates with diagnostic retention evidence')
git('push', 'origin', 'codex/lambda-granular-v3-r10')
print(git('rev-parse', 'HEAD', capture=True).stdout.strip())
print(git('rev-list', '--left-right', '--count', 'HEAD...origin/codex/lambda-granular-v3-r10', capture=True).stdout.strip())
