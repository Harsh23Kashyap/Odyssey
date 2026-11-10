"""Root-review and separately activate an exact source-only runtime bridge."""
from pathlib import Path
import copy
import datetime
import json
import sys

Q = Path(__file__).resolve().parent
CAP = Q.parents[1]
sys.path.insert(0, str(CAP / 'python'))
import actions
import controller
import current_native_qualification_transition as gate
import runtime99_controller_bridge as bridge

sha = actions.digest
now = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
def ref(path, rel=None):
    return {'path': rel or str(path.relative_to(CAP)), 'bytes': path.stat().st_size, 'sha256': sha(path)}
def check(item):
    path = CAP / item['path']
    assert path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(CAP)
    assert sha(path) == item['sha256'] and path.stat().st_size == item['bytes']

if sys.flags.optimize: raise RuntimeError('OPTIMIZED_ASSERTIONS_FORBIDDEN')
with actions.campaign_lock(CAP):
    independent = Q / 'independent-review-result.json'
    assert sha(independent) == '230dc7d215429f1ab2b542ace8709b8783774aa513f2eaa0d18653def3f1cffb'
    opinion = json.loads(independent.read_bytes())
    assert opinion['status'] == 'INDEPENDENT_BRIDGE_DRAFT_REVIEW_PASS_PENDING_ROOT_REVIEW_AND_ACTIVATION'
    assert all(opinion['checks'].values())
    for item in opinion['inputs'].values(): check(item)
    candidate = Q / 'bridge-candidate-v12.json'
    review_template = json.loads((Q / 'bridge-root-review-v12.template.json').read_bytes())
    reviewed = copy.deepcopy(review_template)
    reviewed.update(status='ROOT_REVIEWED_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_V3', reviewed_by='root', reviewed_utc=now())
    assert sorted(k for k in reviewed if reviewed[k] != review_template[k]) == ['reviewed_by', 'reviewed_utc', 'status']
    review_path = Q / 'bridge-root-review-v12.json'; actions.atomic_create_json(review_path, reviewed)
    activation_template = json.loads((Q / 'bridge-activation-v12.template.json').read_bytes())
    activation = copy.deepcopy(activation_template)
    activation.update(status='ACTIVE_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_V3',
                      root_review_ref=ref(review_path, bridge.REVIEW_REL), issued_by='root', issued_utc=now())
    assert sorted(k for k in activation if activation[k] != activation_template[k]) == ['issued_by', 'issued_utc', 'root_review_ref', 'status']
    assert datetime.datetime.fromisoformat(activation['issued_utc']) >= datetime.datetime.fromisoformat(reviewed['reviewed_utc'])
    activation_path = Q / 'bridge-activation-v12.json'; actions.atomic_create_json(activation_path, activation)
    for doc in (reviewed, activation):
        assert all(doc[k] is False for k in ('campaign_admission','deployment_authorized','scientific_qualification_reuse'))
    targets = [(CAP / bridge.CANDIDATE_REL, candidate), (CAP / bridge.REVIEW_REL, review_path), (CAP / bridge.ACTIVATION_REL, activation_path)]
    assert all(not target.exists() for target, _ in targets)
    def body(directory):
        controller.require_no_unresolved_query_dispatches(CAP, json.loads((CAP / 'config/campaign.json').read_bytes()))
        source = gate.verify(CAP, json.loads((CAP / 'config/telemetry-allocation-contract-v2.json').read_bytes()))
        assert source['status'] == 'QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION'
        for target, payload in targets:
            actions.atomic_create(target, payload.read_bytes()); assert sha(target) == sha(payload)
        actual = bridge.validate_active_bridge_authority(CAP)
        output = Q / 'strict-bridge-result.json'; actions.atomic_create_json(output, actual)
        result = {'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10',
                  'status':'BRIDGE_ROOT_REVIEW_AND_SEPARATE_ACTIVATION_ISSUED_STRICT_LOADER_PASSED_NOT_ADMITTED',
                  'completed_utc':now(),'published_refs':[ref(target) for target,_ in targets],
                  'independent_review_ref':ref(independent),'strict_result_ref':ref(output),
                  'current_runtime_identity_unchanged':True,'query_invoked':False,
                  'campaign_admission':False,'deployment_authorized':False,'cap_activated':False}
        proof = Q / 'publication-result.json'; actions.atomic_create_json(proof,result)
        return {**result,'artifact_paths':[proof,output,*[target for target,_ in targets]]}
    receipt = actions.run_action(CAP,'publish-reviewed-v12-runtime99-bridge',[sys.executable,str(Path(__file__).resolve())],body,
        inputs=[Path(__file__).resolve(),independent,candidate,review_path,activation_path,
                CAP/'evidence/source/freeze.json',CAP/'evidence/build/manifest.json'],
        why='Actual root bridge review and separately issued activation after independent source/runtime/owner checks; keep campaign, cap and deployment admission separate')
    print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status'],'result':receipt['result']}))
