import hashlib, json
from pathlib import Path

Q = Path(__file__).resolve().parent
CAP = Q.parents[1]
PINNED_METADATA = {
    'Q/recorder-backpressure-review-20261109-v1/activation-v11/strict-preflight-result-v3.json': (36969, 'c85993c33958d90f7e29e380da768d1b7e7b1ece11ba8316b8c27e8c1b541923'),
    'Q/recorder-backpressure-review-20261109-v1/stage-manifest-v11-v3.json': (17940, 'eecfbe85971a688468001084c49db2b5fa09795adde227c3be5f834401787216'),
    'evidence/deployment/generations/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json': (13755, 'ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee'),
    'evidence/qualification/bounded-async-chunk-commit-v1/hosted-native-build-v1/workflow-v1/toolchain/root-reviewed-toolchain-manifest-v1.json': (3769, 'a21082bb0152134af4898044016841e4696e7018ae6795b3d64a5f5fbcd58eb9'),
    'evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v1/runtime99-parent-v1/build-manifest.json': (12278, '2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b'),
    'evidence/source/objects/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084': (15144781, '99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084'),
}
PINNED_SOURCE_OBJECTS = {
    'python/current_native_qualification_transition.py': ('a0dfef7f96a617f6e7f53fdbb42c23dc4051c5172fe88123ef1fcd2dc96fc4d5', 81611),
    'python/hosted_native_adoption/hosted_native_adoption_candidate.py': ('fc7fd844caa1831418e8826042551e574c85de5c493b90e24ddf93c3eca23a4b', 24400),
}
OUT = Q / 'fixtures/source-layout'
rows = []
for rel, (size, sha) in PINNED_METADATA.items():
    src = CAP / rel
    try:
        raw = src.read_bytes()
    except FileNotFoundError as exc:
        raise SystemExit('PINNED_METADATA_REHYDRATION_REQUIRED:' + rel) from exc
    if len(raw) != size or hashlib.sha256(raw).hexdigest() != sha:
        raise SystemExit('PINNED_METADATA_REF_MISMATCH:' + rel)
    rows.append((rel, raw, size, sha))
for rel, (sha, size) in PINNED_SOURCE_OBJECTS.items():
    src = CAP / 'evidence/source/objects' / sha
    try:
        raw = src.read_bytes()
    except FileNotFoundError as exc:
        raise SystemExit('ARCHIVED_SOURCE_OBJECT_REHYDRATION_REQUIRED:' + sha) from exc
    if len(raw) != size or hashlib.sha256(raw).hexdigest() != sha:
        raise SystemExit('ARCHIVED_SOURCE_OBJECT_MISMATCH:' + rel)
    rows.append((rel, raw, size, sha))
for rel, raw, size, sha in rows:
    dst = OUT / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        if dst.read_bytes() != raw:
            raise SystemExit('FIXTURE_REFUSAL_DIFFERENT_EXISTING_BYTES:' + rel)
    else:
        dst.write_bytes(raw)
manifest_rows = [{'path': rel, 'bytes': size, 'sha256': sha} for rel, _, size, sha in rows]
manifest_rows.sort(key=lambda item: item['path'])
manifest = {
    'schema': 'qualified-runtime99-real-schema-fixture-manifest-v2',
    'fixture_only': True,
    'source_preflight_path': 'Q/recorder-backpressure-review-20261109-v1/activation-v11/strict-preflight-result-v3.json',
    'source_code_materialization': 'Exact bytes rehydrated from evidence/source/objects/<sha256>; mutable live Python modules were not read for these two files.',
    'metadata_materialization': 'Six exact named metadata refs read only after hard-pinned byte-count and SHA-256 verification.',
    'files': manifest_rows,
    'note': 'Exactly these eight files are required. No references are recursively followed.'
}
(Q / 'fixture-manifest.json').write_text(json.dumps(manifest, sort_keys=True, indent=2) + '\n')
