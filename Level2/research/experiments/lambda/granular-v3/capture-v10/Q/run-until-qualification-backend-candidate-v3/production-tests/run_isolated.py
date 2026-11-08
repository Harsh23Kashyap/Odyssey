"""Stage the production test and candidate entrypoint into a temporary CAP-shaped tree."""
import hashlib, json, shutil, subprocess, sys, tempfile
from pathlib import Path
CAP = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
CANDIDATE = Path(__file__).resolve().parents[1] / 'python/campaign.py'
BASE_SHA = '3e65a33fa6f0d8795ae8c1909d1ae5764afbf10bd3c1061edb3b671f59a9ba7a'
BASE = CAP / 'evidence/source/objects' / BASE_SHA
with tempfile.TemporaryDirectory(prefix='qualification-stress-alias-stage-') as td:
    stage = Path(td)
    (stage/'config').mkdir(); (stage/'config/campaign.json').write_text('{}\n')
    (stage/'python').mkdir(); shutil.copyfile(CAP/'python/controller.py', stage/'python/controller.py')
    (stage/'python/campaign.py').write_bytes(CANDIDATE.read_bytes())
    archived = stage/'evidence/source/objects'/BASE_SHA; archived.parent.mkdir(parents=True); shutil.copyfile(BASE, archived)
    (stage/'tests').mkdir(); shutil.copyfile(HERE/'test_qualification_stress_alias.py', stage/'tests/test_qualification_stress_alias.py'); shutil.copyfile(HERE/'test_supplemental_archive_index.py', stage/'tests/test_supplemental_archive_index.py')
    env_path = CAP/'python'
    sys.path.insert(0, str(env_path))
    result = subprocess.run([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', str(stage/'tests'), '-v'],
                            cwd=stage, text=True, capture_output=True,
                            env={**__import__('os').environ, 'PYTHONPATH': str(stage/'python') + ':' + str(env_path)})
    data = {'status': 'PASSED' if result.returncode == 0 else 'FAILED', 'exit_code': result.returncode,
            'stdout': result.stdout, 'stderr': result.stderr,
            'candidate_source_sha256': hashlib.sha256(CANDIDATE.read_bytes()).hexdigest(),
            'production_test_sha256': {
                'tests/test_qualification_stress_alias.py': hashlib.sha256((HERE/'test_qualification_stress_alias.py').read_bytes()).hexdigest(),
                'tests/test_supplemental_archive_index.py': hashlib.sha256((HERE/'test_supplemental_archive_index.py').read_bytes()).hexdigest()},
            'baseline_sha256': hashlib.sha256(BASE.read_bytes()).hexdigest(),
            'baseline_bytes': BASE.stat().st_size, 'stage_injection': True,
            'external_calls': False, 'live_gates_used': False, 'reserve_access': False}
    (HERE/'validation.json').write_text(json.dumps(data, indent=2, sort_keys=True)+'\n')
    print(json.dumps({k:v for k,v in data.items() if k not in ('stdout','stderr')}, sort_keys=True))
    print(result.stdout, end=''); print(result.stderr, end='', file=sys.stderr)
    sys.exit(result.returncode)
