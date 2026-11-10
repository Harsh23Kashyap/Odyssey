import hashlib, json, shutil
from pathlib import Path

CAP = Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10')
Q = CAP / 'Q/qualified-runtime99-controller-build-candidate-20261110-v2'
PREFLIGHT_REL = 'Q/recorder-backpressure-review-20261109-v1/activation-v11/strict-preflight-result-v3.json'
OUT = Q / 'fixtures/source-layout'
preflight_path = CAP / PREFLIGHT_REL
preflight_raw = preflight_path.read_bytes()
preflight = json.loads(preflight_raw)
refs = [preflight['staged_manifest_ref'], *preflight['parent_refs'].values(),
        preflight['native_artifacts']['hosted_toolchain_manifest_ref']]
refs.append({'path': PREFLIGHT_REL, 'bytes': len(preflight_raw), 'sha256': hashlib.sha256(preflight_raw).hexdigest()})
for ref in refs:
    src = CAP / ref['path']
    raw = src.read_bytes()
    if len(raw) != ref['bytes'] or hashlib.sha256(raw).hexdigest() != ref['sha256']:
        raise SystemExit('FIXTURE_SOURCE_REF_MISMATCH:' + ref['path'])
    dst = OUT / ref['path']
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(raw)
for rel in ('python/current_native_qualification_transition.py',
            'python/hosted_native_adoption/hosted_native_adoption_candidate.py'):
    raw = (CAP / rel).read_bytes()
    dst = OUT / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(raw)
manifest = []
for ref in refs:
    manifest.append({'path': ref['path'], 'bytes': ref['bytes'], 'sha256': ref['sha256']})
for rel in ('python/current_native_qualification_transition.py',
            'python/hosted_native_adoption/hosted_native_adoption_candidate.py'):
    p = OUT / rel; raw = p.read_bytes()
    manifest.append({'path': rel, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
manifest.sort(key=lambda row: row['path'])
(Q / 'fixture-manifest.json').write_text(json.dumps({
    'schema': 'qualified-runtime99-real-schema-fixture-manifest-v1',
    'fixture_only': True,
    'source_preflight_path': PREFLIGHT_REL,
    'files': manifest,
    'note': 'Only explicitly referenced static preflight metadata and exact gate/adoption source bytes are copied. No refs are recursively followed.'
}, sort_keys=True, indent=2) + '\n')
