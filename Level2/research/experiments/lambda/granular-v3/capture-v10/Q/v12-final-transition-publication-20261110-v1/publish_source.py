"""Issue an actual source-only review after independent review and local proof."""
from pathlib import Path
import copy
import datetime
import json
import sys

Q = Path(__file__).resolve().parent
CAP = Q.parents[1]
DRAFT = CAP / 'Q/v12-final-transition-metadata-drafts-20261110-v1'
sys.path.insert(0, str(CAP / 'python'))
import actions
import controller
import current_native_qualification_transition as gate

sha = actions.digest

def ref(path):
    return {'path': str(path.relative_to(CAP)), 'bytes': path.stat().st_size, 'sha256': sha(path)}

def check(ref):
    path = CAP / ref['path']
    assert path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(CAP)
    assert sha(path) == ref['sha256']
    assert 'bytes' not in ref or path.stat().st_size == ref['bytes']
    return path

if sys.flags.optimize:
    raise RuntimeError('OPTIMIZED_ASSERTIONS_FORBIDDEN')
with actions.campaign_lock(CAP):
    independent = DRAFT / 'independent-source-review.json'
    assert sha(independent) == 'a7e4f1ce1ed5349226b821b1004eef256a5689872d71e3e76da07edfd700dc11'
    review_doc = json.loads(independent.read_bytes())
    assert review_doc['status'] == 'INDEPENDENT_SOURCE_REVIEW_CONDITIONAL_PASS_DRAFT_ONLY'
    # All review-bound historical docs remain unchanged; fresh proof strengthens
    # the optimization-level condition without mutating the original result.
    for item in review_doc['inputs'].values() if 'inputs' in review_doc else review_doc['pinned_inputs'].values():
        check(item)
    closure_path = CAP / 'Q/v12-source-object-closure-20261110-v1/root-review-v2.json'
    closure = json.loads(closure_path.read_bytes())
    assert closure['reviewed_by'] == 'root' and closure['python_optimization_level'] == 0
    closure_proof = json.loads(check(closure['proof_ref']).read_bytes())
    assert closure_proof['python_optimization_level'] == 0
    check(closure_proof['source_freeze_ref']); check(closure_proof['build_manifest_ref'])
    assert closure_proof['source_rows'] == 46015 and closure_proof['reviewed_patch_paths_verified'] == 33
    contract = DRAFT / 'source-contract-candidate-v12.draft.json'
    candidate = DRAFT / 'source-transition-candidate-v12.draft.json'
    template = DRAFT / 'source-transition-root-review-v12.draft.json'
    assert sha(contract) == 'cc55252ae258920ced0f8aa9df33d3139dceab8056159dbcf3cd4cbecbd2f977'
    assert sha(candidate) == '52ca26706538a71f09cf51dab702c08c670b4c9cf423e7f06fa96be185930b4c'
    original = json.loads(template.read_bytes()); finalized = copy.deepcopy(original)
    finalized.update(status='ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V3',
                     reviewed_by='root', reviewed_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                     source_object_closure_review_ref=ref(closure_path))
    assert sorted(k for k in finalized if finalized[k] != original[k]) == ['reviewed_by', 'reviewed_utc', 'source_object_closure_review_ref', 'status']
    assert finalized['full_installed_test_suite_passed'] is True
    verify_terminal = CAP / 'evidence/actions/15e448f2924348718e8616cb647fc746/terminal.json'
    verified = json.loads(verify_terminal.read_bytes())
    assert verified['status'] == 'SUCCEEDED' and verified['result']['status'] == 'VERIFIED_LOCAL_ONLY'
    assert all(finalized[k] is False for k in ('campaign_admission', 'deployment_authorized', 'scientific_qualification_reuse'))
    final_file = Q / 'source-transition-root-review-v12.json'
    actions.atomic_create_json(final_file, finalized)
    targets = [(CAP / gate.RUNTIME99_SOURCE_CONTRACT_PATH, contract),
               (CAP / gate.RUNTIME99_SOURCE_CANDIDATE_PATH, candidate),
               (CAP / gate.RUNTIME99_SOURCE_REVIEW_PATH, final_file)]
    assert all(not target.exists() for target, _ in targets)
    def body(directory):
        controller.require_no_unresolved_query_dispatches(CAP, json.loads((CAP / 'config/campaign.json').read_bytes()))
        check(closure_proof['source_freeze_ref']); check(closure_proof['build_manifest_ref'])
        for target, source in targets:
            actions.atomic_create(target, source.read_bytes())
            assert sha(target) == sha(source)
        allocation = json.loads((CAP / 'config/telemetry-allocation-contract-v2.json').read_bytes())
        result = gate.verify(CAP, allocation)
        assert result['status'] == 'QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION'
        assert result['campaign_admission'] is False and result['deployment_authorized'] is False
        output = Q / 'source-verifier-result.json'; actions.atomic_create_json(output, result)
        proof = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
                 'status': 'SOURCE_TRANSITION_REVIEW_PUBLISHED_STRICT_VERIFIER_PASSED_NOT_ADMITTED',
                 'completed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                 'published_refs': [ref(target) for target, _ in targets],
                 'independent_review_ref': ref(independent), 'closure_review_ref': ref(closure_path),
                 'strict_result_ref': ref(output), 'query_invoked': False,
                 'bridge_activated': False, 'cap_activated': False, 'campaign_admission': False}
        proof_path = Q / 'source-publication-result.json'; actions.atomic_create_json(proof_path, proof)
        return {**proof, 'artifact_paths': [proof_path, output, *[target for target, _ in targets]]}
    receipt = actions.run_action(CAP, 'publish-reviewed-v12-source-transition', [sys.executable, str(Path(__file__).resolve())], body,
        inputs=[Path(__file__).resolve(), independent, closure_path, contract, candidate, template,
                final_file, verify_terminal, CAP / 'evidence/source/freeze.json', CAP / 'evidence/build/manifest.json'],
        why='Publish actual independently reviewed source-only transition after complete fresh verification and source-object closure; keep bridge/cap/admission closed')
    print(json.dumps({'action_id': receipt['action_id'], 'status': receipt['status'], 'result': receipt['result']}))
