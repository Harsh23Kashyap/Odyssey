"""Preserve the current controller manifest and select the unchanged native parent."""
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
import actions
import campaign
from combined_allocation_qualification import PARENT_INDEX_REF, read_ref


def body(directory):
    campaign.require_gate(ROOT, 'freeze-source')
    parent_ref = read_ref(ROOT, PARENT_INDEX_REF)['references']['evidence/build/manifest.json']
    parent = read_ref(ROOT, parent_ref)
    current_path = ROOT / 'evidence/build/manifest.json'
    current = json.loads(current_path.read_bytes())
    assert current['controller_transition']['parent_build_sha256'] == parent_ref['sha256']
    for key in ('package_sha256', 'telemetry_layer_sha256'):
        assert current[key] == parent[key]
    actions.atomic_create(directory / 'previous-controller-manifest.json', current_path.read_bytes())
    actions.supersede_json(current_path, parent, ROOT / 'evidence/build/manifest-history')
    assert actions.digest(current_path) == parent_ref['sha256']
    return {'status': 'UNCHANGED_NATIVE_PARENT_SELECTED_FOR_REVIEWED_CONTROLLER_SUCCESSOR',
            'artifact_paths': [current_path, directory / 'previous-controller-manifest.json'],
            'cloud_changed': False, 'query_invoked': False}


if __name__ == '__main__':
    with actions.campaign_lock(ROOT):
        receipt = actions.run_action(ROOT, 'select-preserved-native-parent', sys.argv, body,
            inputs=[Path(__file__), ROOT / PARENT_INDEX_REF['path'], ROOT / 'evidence/build/manifest.json'],
            why='Preserve prior controller manifest and reuse only exact unchanged qualified native bytes.')
        print(json.dumps({'action_id': receipt['action_id'], 'status': receipt['status'], 'result': receipt['result']}, default=str))
