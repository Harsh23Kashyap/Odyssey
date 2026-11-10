"""Amend the prefreeze plan explicitly; change only reviewed test bytes."""
from pathlib import Path
import copy
import datetime
import importlib.util
import json
import os
import shutil
import sys
import tempfile

Q = Path(__file__).resolve().parent
CAP = Q.parents[1]
sys.path.insert(0, str(CAP / 'python'))
import actions
import controller
import current_native_qualification_transition as gate

PUBLIC = CAP / 'Q/recorder-backpressure-review-20261109-v1/activation-v12/source-transition/prefreeze-source-root-review-v1.json'
TEST = CAP / 'tests/test_auxiliary_schema.py'
CANDIDATE = Q / 'test_auxiliary_schema.py'

def ref(path):
    return {'path': str(path.relative_to(CAP)), 'bytes': path.stat().st_size,
            'sha256': actions.digest(path)}

def verify(ref):
    path = CAP / ref['path']
    assert path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(CAP)
    assert actions.digest(path) == ref['sha256']
    assert 'bytes' not in ref or path.stat().st_size == ref['bytes']
    return path

if sys.flags.optimize:
    raise RuntimeError('OPTIMIZED_ASSERTIONS_FORBIDDEN')
with actions.campaign_lock(CAP):
    independent = Q / 'independent-review-result.json'
    assert actions.digest(independent) == '6340fefee1f8000b5c9fd0afd62f95c502284db16a0a48f7c36cb627dd4aac67'
    reviewed = json.loads(independent.read_bytes())
    assert all(reviewed['checks'].values())
    for item in reviewed['pinned_inputs'].values(): verify(item)
    assert actions.digest(TEST) == 'e04e9a2fa01c7a8ebe372dd43f0645f49ea00abda5729222922012465f0cde4f'
    assert actions.digest(CANDIDATE) == '591a20d0e68e5fdc0dc70ba86dcac684c7eed7a7badb63eba7c08151d890fe75'
    old_raw = PUBLIC.read_bytes()
    assert actions.digest(PUBLIC) == 'acf786dcf80e93f67ee3b424a99b9f411674af6fd01017cd4988e9c836a75f35'
    previous = json.loads(old_raw)
    original_stage = verify(previous['staged_manifest_ref'])
    manifest = json.loads(original_stage.read_bytes())
    assert len(manifest['files']) == 33
    def body(directory):
        controller.require_no_unresolved_query_dispatches(CAP, json.loads((CAP / 'config/campaign.json').read_bytes()))
        stage = Q / 'amended-source-plan'
        stage.mkdir(exist_ok=False)
        for row in manifest['files']:
            old = original_stage.parent / 'staged' / row['path']
            assert actions.digest(old) == row['staged_sha256']
            assert (old.stat().st_mode & 0o777) == row['staged_mode']
            source = CANDIDATE if row['path'] == 'tests/test_auxiliary_schema.py' else old
            target = stage / 'staged' / row['path']
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target); os.chmod(target, row['staged_mode'])
            row['staged_bytes'] = target.stat().st_size
            row['staged_sha256'] = actions.digest(target)
        manifest['candidate_epoch'] = 'v12-independent-test-origin-amendment-v1'
        manifest['test_origin_amendment_ref'] = ref(independent)
        stage_path = stage / 'stage-manifest.json'
        actions.atomic_create_json(stage_path, manifest)
        allocation = json.loads((CAP / 'config/telemetry-allocation-contract-v2.json').read_bytes())
        preflight = gate.preflight_runtime99_controller_successor(CAP, allocation, ref(stage_path))
        assert len(preflight['source_patch_paths']) == 33
        old_map = previous['source_patch_map']
        changed = [p for p in old_map if old_map[p] != preflight['source_patch_map'][p]]
        assert changed == ['tests/test_auxiliary_schema.py'], changed
        preflight_path = stage / 'strict-preflight-result.json'
        actions.atomic_create_json(preflight_path, preflight)
        amended = copy.deepcopy(previous)
        amended.update(reviewed_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                       staged_manifest_ref=ref(stage_path), preflight_result_ref=ref(preflight_path),
                       source_patch_map=preflight['source_patch_map'],
                       prior_prefreeze_review_ref=ref(PUBLIC),
                       independent_source_preflight_review_ref=ref(independent),
                       test_origin_amendment_ref=ref(Q / 'source-identity.json'),
                       targeted_amendment_validation_ref=ref(Q / 'result.json'))
        amended['prior_focused_two_module_validation_ref'] = amended.pop('focused_two_module_validation_ref')
        amended['scope'] = 'Exact v12 controller-only prefreeze source-plan amendment: only the reviewed production-module selection inside one test changes; existing gates and scientific admission remain closed'
        amended['known_limitations'].append('The earlier full installed suite ran 905 tests with one import-origin error. The reviewed candidate passes nine affected-class checks; the entire amended installed suite must rerun before freeze/build/admission.')
        review_path = stage / 'prefreeze-source-root-review-amended.json'
        actions.atomic_create_json(review_path, amended)
        actions.atomic_create(Q / 'preimage-test_auxiliary_schema.py', TEST.read_bytes())
        actions.atomic_create(Q / 'prefreeze-review-before-amendment.json', old_raw)
        # Publish only the explicitly root-reviewed plan, retaining exact history.
        actions.supersede_json(PUBLIC, amended, Q / 'review-history')
        fd, name = tempfile.mkstemp(prefix='.test-origin-', dir=TEST.parent)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(CANDIDATE.read_bytes()); stream.flush(); os.fsync(stream.fileno())
            os.chmod(name, TEST.stat().st_mode & 0o777); os.replace(name, TEST)
        finally:
            if os.path.exists(name): os.unlink(name)
        module_path = CAP / 'python/hosted_native_adoption/hosted_native_adoption_candidate.py'
        spec = importlib.util.spec_from_file_location('amended_v12_actual_adoption', module_path)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        bridge = module.runtime99_controller_source_bridge(CAP)
        assert bridge['source_patch_map'] == preflight['source_patch_map']
        proof = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
                 'status': 'TEST_ORIGIN_FIX_INSTALLED_EXPLICIT_PLAN_AMENDED_BRIDGE_PASSED_NOT_ADMITTED',
                 'completed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                 'changed_source_paths': changed, 'new_test_ref': ref(TEST),
                 'stage_ref': ref(stage_path), 'review_ref': ref(PUBLIC),
                 'bridge_status': bridge['status'], 'query_invoked': False,
                 'canonical_freeze_changed': False, 'canonical_build_changed': False,
                 'next': 'Ordinary prepare, references and full verify-local before freeze/build and final admission'}
        output = Q / 'integration-result.json'; actions.atomic_create_json(output, proof)
        return {**proof, 'artifact_paths': [output, TEST, PUBLIC, stage_path, preflight_path, review_path]}
    receipt = actions.run_action(CAP, 'amend-v12-test-import-origin-source-plan', [sys.executable, str(Path(__file__).resolve())], body,
        inputs=[Path(__file__).resolve(), independent, CANDIDATE, TEST, PUBLIC, original_stage, Q / 'result.json'],
        why='Fix the reproduced import-order test defect while retaining exact assertions and explicitly amending the prefreeze source plan; no scientific or dispatch authority')
    print(json.dumps({'action_id': receipt['action_id'], 'status': receipt['status'], 'result': receipt['result']}))
