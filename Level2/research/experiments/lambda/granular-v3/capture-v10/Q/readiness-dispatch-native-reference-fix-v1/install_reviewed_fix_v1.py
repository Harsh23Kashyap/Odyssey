"""Install the reviewed dispatch fix and preserve/retire the prior graph."""
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'python'))
import campaign

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()

def create(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())

sources = {
    'python/readiness_budget_epoch_admission.py': ('90f785a27f53ee58f4b45e534a6431e60ceca67b6d645570cc2720eb0b014499', 'f2c24fc324d385b9d222745a661fca60ef91cccd07167caa4db2d28777c70f82'),
    'python/readiness_cell_cap_extension.py': ('dcc57c03d1dd84f6ad9d19e188d842c4ceacf7909763620509e3582f01715c2a', '03549156af37a8abc6825265bbdfd81530f9b494e28e6fd96df3fe5491705159'),
    'tests/test_readiness_budget_epoch_admission.py': ('abc87a35bb58b2dce3fcd6ee22fed41b59c702a4f748efe7c364b00c7da69d2e', 'cc12df2658a51d9064c5ef3312dcf6a8b2e488025233153295e713c94f9eabef'),
}
with campaign.campaign_lock(ROOT):
    assert sha((ROOT / 'evidence/source/freeze.json').read_bytes()) == 'e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1'
    assert sha((ROOT / 'evidence/build/manifest.json').read_bytes()) == 'ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504'
    rows = [json.loads(line) for line in (ROOT / 'evidence/raw/readiness.jsonl').read_text().splitlines() if line.strip()]
    dispatches = {row['attempt_id'] for row in rows if row.get('record_type') == 'DISPATCH'}
    settled = {row['attempt_id'] for row in rows if row.get('record_type') in ('OUTCOME', 'RESOLUTION')}
    assert len(dispatches) == len(settled) == 118 and dispatches == settled
    graph = json.loads((ROOT / 'Q/runtime99-bridge-cap-graph-issuer-v3/runs/aa2b08970f0545c28a60f2c354cbafbe/terminal.json').read_bytes())
    assert graph['status'] == 'LOCAL_BRIDGE_CAP_GRAPH_VALIDATED_NOT_CAMPAIGN_ADMISSION'
    graph_refs = graph['written_refs']
    assert len(graph_refs) == 6
    before, after = {}, {}
    for ref in graph_refs:
        path = ROOT / ref['path']
        assert ref['path'].startswith('evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/')
        assert path.is_file() and not path.is_symlink()
        raw = path.read_bytes()
        assert len(raw) == ref['bytes'] and sha(raw) == ref['sha256']
        before[ref['path']] = raw
    for path, (old_sha, new_sha) in sources.items():
        assert not (ROOT / path).is_symlink()
        raw = (ROOT / path).read_bytes()
        planned = (HERE / 'candidate' / path).read_bytes()
        assert sha(raw) == old_sha and sha(planned) == new_sha
        before[path], after[path] = raw, planned
    cap_path = next(ref['path'] for ref in graph_refs if ref['path'].endswith('/candidate-v4.json'))
    cap = json.loads(before[cap_path])
    scope = cap['scope']
    assert cap['source_pins']['python/readiness_budget_epoch_admission.py'] == {'bytes': 67992, 'sha256': sources['python/readiness_budget_epoch_admission.py'][0]}
    cap['source_pins']['python/readiness_budget_epoch_admission.py'] = {'bytes': len(after['python/readiness_budget_epoch_admission.py']), 'sha256': sources['python/readiness_budget_epoch_admission.py'][1]}
    assert cap['scope'] == scope and cap['status'] == 'OWNER_APPROVED_ROOT_REVIEW_PENDING'
    after[cap_path] = encode(cap)
    out = HERE / 'materialization-v1'
    out.mkdir(exist_ok=False)
    started = {'status': 'STARTED_SOURCE_FIX_AND_GRAPH_RETIREMENT', 'started_utc': datetime.now(timezone.utc).isoformat(),
               'before_refs': [{'path': p, 'bytes': len(b), 'sha256': sha(b)} for p, b in before.items()],
               'after_refs': [{'path': p, 'bytes': len(b), 'sha256': sha(b)} for p, b in after.items()],
               'readiness_dispatches': 118, 'readiness_settled': 118, 'attempt_caps_changed': False,
               'query_invoked': False, 'campaign_admission': False}
    create(out / 'started.json', encode(started))
    for path, raw in before.items():
        create(out / 'beforeimages' / path, raw)
        assert (out / 'beforeimages' / path).read_bytes() == raw
    for ref in graph_refs:
        if ref['path'] != cap_path:
            (ROOT / ref['path']).unlink()
    for path, raw in after.items():
        target = ROOT / path
        temporary = target.with_name(target.name + '.dispatch-reference-fix.tmp')
        create(temporary, raw)
        os.replace(temporary, target)
        assert target.read_bytes() == raw
    terminal = dict(started, status='SOURCE_FIX_INSTALLED_PRIOR_GRAPH_RETAINED_PENDING_QUALIFICATION',
                    completed_utc=datetime.now(timezone.utc).isoformat())
    create(out / 'terminal.json', encode(terminal))
    print(json.dumps({'status': terminal['status'], 'sources_updated': 3, 'graph_documents_retired': 5,
                      'pending_cap_candidate_sha256': sha(after[cap_path]), 'query_invoked': False}))
