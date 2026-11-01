"""Record the byte-protection context for reviewed historical COW preparation."""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
TOOL = ROOT / 'evidence/qualification/historical-apfs-cow-consolidation-candidate-v1/cow.py'
TOOL_SHA = 'd4d5f14bff8766057e00d2c4bdb613206d3c88dd93c404f0c222a9dd9b9bbdb4'
SOURCE_PLAN = ROOT / 'evidence/qualification/compiler-cache-s3-actual-plan-v2/plan.json'


def main():
    assert hashlib.sha256(TOOL.read_bytes()).hexdigest() == TOOL_SHA
    spec = importlib.util.spec_from_file_location('reviewed_historical_cow', TOOL)
    cow = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cow)
    sys.path.insert(0, str(ROOT / 'python'))
    from actions import run_action

    def construct(directory):
        refs = {}

        def add(root_name, ref):
            key = (root_name, ref['path'])
            value = {k: ref[k] for k in ('path', 'bytes', 'sha256')}
            if key in refs:
                assert refs[key] == value, ('CONFLICTING_PROTECTION', key)
            refs[key] = value

        def actual(root_name, relative):
            base = ROOT if root_name == 'capture' else ROOT.parent
            add(root_name, cow.reference(base, cow.safe(base, relative)))

        source = json.loads(SOURCE_PLAN.read_bytes())
        for ref in source['protected_refs']:
            add('capture', ref)
        for relative in ('config/campaign.json', 'evidence/source/freeze.json',
                         'evidence/build/manifest.json'):
            actual('capture', relative)
        for gate in sorted((ROOT / 'evidence/gates').glob('*.json')):
            assert not any(x in gate.name.casefold() for x in ('reserve', 'confirmation'))
            actual('capture', str(gate.relative_to(ROOT)))
            actual('capture', json.loads(gate.read_bytes())['receipt_path'])
        for relative in (
            'evidence/qualification/historical-bundle-pair-census-v1/census.json',
            'evidence/qualification/historical-crosscapture-duplicate-census-v1/census.json',
            'evidence/historical-import/EXPORT-MANIFEST.json',
            'evidence/historical/v2/index.json',
            'evidence/historical-import/v2/index.json',
            'evidence/actions/27d85f3f15b848c1bd985867c9a34f9b/started.json',
            'evidence/actions/27d85f3f15b848c1bd985867c9a34f9b/terminal.json',
        ):
            actual('base', relative)
        absent = [{'root': 'capture', 'path': 'evidence/control/stop-resumed.json'}]
        assert not (ROOT / absent[0]['path']).exists()
        stop = 'evidence/control/stop-request.json'
        if (ROOT / stop).exists():
            actual('capture', stop)
        else:
            absent.append({'root': 'capture', 'path': stop})
        context = {'semantics': 'BYTE_IDENTITY_ONLY',
                   'refs': [{'root': key[0], 'ref': value}
                            for key, value in sorted(refs.items())],
                   'absent': absent}
        _, pairs = cow.all_authorities(ROOT.parent, True)
        destinations = {ROOT.parent / p['destination'] for p in pairs}
        overlap = [item for item in context['refs']
                   if cow.safe(ROOT if item['root'] == 'capture' else ROOT.parent,
                               item['ref']['path']) in destinations]
        assert not overlap, 'REQUIRED_AUTHORITY_OVERLAPS_SELECTED_DESTINATION'
        cow.protected(ROOT, ROOT.parent, context)
        output = HERE / 'context.json'
        cow.create(output, context)
        coverage = HERE / 'coverage.json'
        cow.create(coverage, {
            'status': 'PROTECTED_BYTE_CONTEXT_VERIFIED_NOT_COW_APPROVAL',
            'producer_action_id': Path(directory).name,
            'protected_ref_count': len(context['refs']),
            'initial_protected_refs': len(source['protected_refs']),
            'exact_pair_count': len(pairs),
            'selected_destination_authority_overlaps': overlap,
            'payload_protection': 'Exact canonical/index/export SHA identities are checked inside native pair preparation and apply; no payload is cloned here.',
            'sdk_calls': 0, 'clones': 0, 'replacements': 0,
        })
        return {'artifact_paths': [output, coverage], 'context_ref': cow.reference(ROOT, output)}

    receipt = run_action(ROOT, 'engineering-command',
                         [sys.executable, str(Path(__file__).resolve())], construct,
                         inputs=[Path(__file__).resolve(), TOOL, SOURCE_PLAN],
                         why='Bind existing protected artifacts and ordinary gate authorities before exact historical COW preparation; no selected payload hashing or replacement.')
    print(json.dumps({'action_id': receipt['action_id'], 'status': receipt['status']}))


if __name__ == '__main__':
    main()
