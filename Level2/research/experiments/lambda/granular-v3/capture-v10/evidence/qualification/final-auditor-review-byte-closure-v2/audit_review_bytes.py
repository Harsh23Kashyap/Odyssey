"""Finite read-only review-byte audit; recovered historical bytes are separate outputs."""
import hashlib
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
PACKET = ROOT / 'evidence/qualification/calibration-epoch-final-auditor-contract-v1'
REVIEWS = ROOT / 'evidence/qualification/calibration-epoch-controller-review-v1'
NAMES = ('review-final-auditor-contract-v1.json',
         'review-final-auditor-contract-pins-corrected-v1.json',
         'review-final-auditor-contract-frozen-v1.json')


def sha(raw): return hashlib.sha256(raw).hexdigest()

def references(value):
    if isinstance(value, dict):
        if all(k in value for k in ('path', 'sha256', 'bytes')):
            yield value
        for x in value.values(): yield from references(x)
    elif isinstance(value, list):
        for x in value: yield from references(x)


def resolve(path, expected, size=None):
    rel = Path(path)
    if rel.is_absolute() or '..' in rel.parts or any('reserve' in x.lower() or 'confirmation' in x.lower() for x in rel.parts):
        raise ValueError('REFERENCE_SCOPE')
    candidates = [ROOT / rel, HERE / 'recovered' / expected, ROOT / 'evidence/source/objects' / expected]
    if str(rel) == 'python/calibration_epoch_auditor_contract.json':
        candidates.append(PACKET / 'source-contract.candidate.json')
    if str(rel).startswith('python/') or str(rel).startswith('tests/'):
        candidates += [PACKET / 'candidate' / rel,
            ROOT / 'evidence/qualification/calibration-epoch-runtime-bridge-v1/candidate' / rel]
    for p in candidates:
        if p.is_file() and not p.is_symlink():
            raw = p.read_bytes()
            if sha(raw) == expected and (size is None or len(raw) == size):
                return {'actual_path': str(p.relative_to(ROOT)), 'bytes': len(raw), 'sha256': sha(raw)}
    return None


def audit():
    refs = []; managed = []; inventory = []; visited = set()
    def check(ref, origin):
        key = (ref['path'], ref['sha256'], ref['bytes'])
        actual = resolve(*key)
        refs.append({'origin': origin, 'requested_ref': ref, 'recovered_ref': actual,
                     'status': 'BYTES_VERIFIED' if actual else 'MISSING_EXACT_BYTES'})
        if actual and key not in visited:
            visited.add(key)
            if Path(ref['path']).name in ('source-contract.candidate.json', 'original-source-contract.json', 'original-source-review.json', 'calibration_epoch_auditor_contract.json'):
                value = json.loads((ROOT / actual['actual_path']).read_bytes())
                for path, expected in value.get('managed_source_hashes', {}).items():
                    found = resolve(path, expected)
                    managed.append({'contract_ref': ref, 'subject_path': path, 'sha256': expected,
                                    'recovered_ref': found, 'status': 'BYTES_VERIFIED' if found else 'MISSING_EXACT_BYTES'})
                for child in references(value): check(child, ref['path'])
            if Path(ref['path']).name == 'inventory.json':
                value = json.loads((ROOT / actual['actual_path']).read_bytes())
                for path, metadata in value['files'].items():
                    target = str(Path(ref['path']).parent / path)
                    found = resolve(target, metadata['sha256'], metadata['bytes'])
                    inventory.append({'inventory_ref': ref, 'path': target, **metadata,
                        'recovered_ref': found, 'status': 'BYTES_VERIFIED' if found else 'MISSING_EXACT_BYTES'})
    review_refs=[]
    for name in NAMES:
        p=REVIEWS/name;raw=p.read_bytes();review_refs.append({'path':str(p.relative_to(ROOT)),'bytes':len(raw),'sha256':sha(raw)})
        for ref in references(json.loads(raw)): check(ref,name)
    missing=[x for x in refs+managed+inventory if x['status']!='BYTES_VERIFIED']
    return {'status':'COMPLETE_REFERENCED_BYTE_CLOSURE' if not missing else 'PARTIAL_MISSING_HISTORICAL_BYTES',
        'cloud_calls':0,'active_source_changed':False,'reviews_modified':False,
        'review_refs':review_refs,'references':refs,'managed_source_subjects':managed,
        'inventory_subjects':inventory,'missing':missing,
        'limitation':'Only the explicit three reviews and their finite source-contract/inventory references; no broad archive closure claim.'}


if __name__ == '__main__': print(json.dumps(audit(),sort_keys=True,indent=2))
