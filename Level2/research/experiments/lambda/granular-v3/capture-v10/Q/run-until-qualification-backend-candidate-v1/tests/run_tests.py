import hashlib, json, subprocess, sys
from pathlib import Path
root = Path(__file__).resolve().parents[3]
tests = Path(__file__).resolve().parent
result = subprocess.run([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', str(tests), '-v'], cwd=root, text=True, capture_output=True)
record = {'status': 'PASSED' if result.returncode == 0 else 'FAILED', 'exit_code': result.returncode,
          'stdout': result.stdout, 'stderr': result.stderr,
          'backend_source_sha256': hashlib.sha256((root/'python/campaign.py').read_bytes()).hexdigest(),
          'backend_source_bytes': (root/'python/campaign.py').stat().st_size,
          'candidate_source_sha256': hashlib.sha256((tests.parent/'python/campaign.py').read_bytes()).hexdigest(),
          'tests_sha256': hashlib.sha256((tests/'test_candidate.py').read_bytes()).hexdigest(),
          'network_or_dispatch': False, 'reserve_access': False, 'core_modified': False}
out = tests.parent/'validation-v1.json'
out.write_text(json.dumps(record, indent=2, sort_keys=True)+'\n')
print(json.dumps({k:v for k,v in record.items() if k not in ('stdout','stderr')}, sort_keys=True))
print(result.stdout, end=''); print(result.stderr, end='', file=sys.stderr)
sys.exit(result.returncode)
