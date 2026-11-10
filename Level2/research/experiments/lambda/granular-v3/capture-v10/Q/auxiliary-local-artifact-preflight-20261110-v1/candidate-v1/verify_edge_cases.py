"""Exercise the candidate collector with isolated duplicate evidence inputs."""
from pathlib import Path
import datetime
import hashlib
import json
import sys
import tempfile

folder = Path(__file__).resolve().parent
root = folder.parents[2]
sys.path[:0] = [str(folder), str(root / 'python')]
start = {'status': 'STARTED', 'utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
         'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
         'scope': 'Candidate-only injected evidence cases; no source/gate/cloud changes'}
(folder / 'edge-check-STARTED.json').write_text(json.dumps(start, indent=2) + '\n')
import auxiliary_roles as loader
import campaign

checks = []
with tempfile.TemporaryDirectory() as tmp:
    local = Path(tmp)
    (local / 'ok').write_bytes(b'fixture')
    base = {'path': 'ok', 'sha256': hashlib.sha256(b'fixture').hexdigest()}
    for name, ref in [
        ('path-null', dict(base, path=None)),
        ('path-integer', dict(base, path=1)),
        ('sha-null', dict(base, sha256=None)),
        ('sha-integer', dict(base, sha256=1)),
        ('sha-short', dict(base, sha256='a')),
        ('backslash-path', dict(base, path='sub\\ok')),
    ]:
        try:
            loader.bound(local, ref)
        except (ValueError, TypeError):
            checks.append(name)
        else:
            raise AssertionError(name)

config = campaign.configuration(root)
baseline = loader.qualification_artifacts(root, config, Path(loader.T_MANIFEST))
manifest = json.loads((root / loader.T_MANIFEST).read_bytes())
qualification_raw = (root / manifest['qualification']['path']).read_bytes()
original_loads = json.loads
original_role_loader = loader.load_t_role
for mode in ('duplicate-identical', 'duplicate-conflicting-hash', 'duplicate-conflicting-size'):
    active = [False]
    def role_loader(*args, **kwargs):
        role = original_role_loader(*args, **kwargs)
        active[0] = True
        return role
    def injected_loads(value, *args, **kwargs):
        document = original_loads(value, *args, **kwargs)
        if active[0] and value == qualification_raw:
            reference = dict(document['evidence'][0])
            path = root / reference['path']
            reference['bytes'] = path.stat().st_size
            if mode == 'duplicate-conflicting-hash':
                reference['sha256'] = '0' * 64
            if mode == 'duplicate-conflicting-size':
                reference['bytes'] += 1
            document['evidence'].append(reference)
        return document
    try:
        loader.load_t_role = role_loader
        json.loads = injected_loads
        try:
            actual = loader.qualification_artifacts(root, config, Path(loader.T_MANIFEST))
        except ValueError:
            if mode == 'duplicate-identical':
                raise
        else:
            if mode != 'duplicate-identical' or actual != baseline:
                raise AssertionError(mode)
        checks.append(mode)
    finally:
        loader.load_t_role = original_role_loader
        json.loads = original_loads

result = {'status': 'ISOLATED_EDGE_CASES_PASSED_NOT_ADMISSION',
          'utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
          'checks': checks, 'baseline_artifact_count': len(baseline),
          'qualification_evidence_mutation': 'In-memory candidate collector input only, after original role validation',
          'live_source_changed': False, 'gate_published': False, 'cloud_dispatch': False,
          'reserve_access': False}
(folder / 'edge-check-result.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result))
