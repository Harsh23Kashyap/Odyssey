"""Issue root's exact local graph decision after the positive read-only plan."""
import hashlib
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
path = HERE / 'issue_graph_v3_candidate.py'
assert hashlib.sha256(path.read_bytes()).hexdigest() == 'e8f4499b5fbb74de17f52979ce1653d077fb42bd2a531f75c94f58831c680ff5'
spec = importlib.util.spec_from_file_location('root_decision_bridge_issuer', path)
issuer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(issuer)
saved = json.loads((HERE / 'root-readonly-plan-v1.json').read_bytes())
manifest_ref = saved['issuer_input_manifest_ref']
actual = issuer.run_readonly_plan(manifest_ref['path'], manifest_ref['sha256'])
assert actual == saved and actual['writes_performed'] is False
decision = {'schema': 'runtime99-bridge-cap-graph-issuer-root-decision-v3',
            'status': 'ROOT_APPROVED_LOCAL_BRIDGE_CAP_GRAPH_WRITES_ONLY_V3',
            'mode': 'LOCAL_GRAPH_ISSUANCE_ONLY', 'issuer_ref': actual['issuer_ref'],
            'issuer_input_manifest_ref': manifest_ref,
            'source_package_closure_ref': actual['source_package_closure_ref'],
            'source_package_closure_review_ref': actual['source_package_closure_review_ref'],
            'source_freeze_ref': actual['successor']['freeze_ref'],
            'successor_build_ref': actual['successor']['build_ref'],
            'build_rekey_terminal_ref': actual['publication']['build_rekey_terminal_ref'],
            'build_rekey_result_ref': actual['publication']['build_rekey_result_ref'],
            'strict_source_gate_ref': actual['source']['strict_gate_ref'],
            'source_candidate_ref': actual['source']['candidate_ref'],
            'source_review_ref': actual['source']['review_ref'], 'runtime_parent': actual['runtime_parent'],
            'owner_consent_ref': actual['owner_consent_ref'],
            'runtime_continuity_result_ref': actual['runtime_continuity_refs']['result_ref'],
            'owner_scope': actual['owner_scope'], 'allowed_write_paths': actual['allowed_write_paths'],
            'execution_receipt_root': actual['execution_receipt_root'],
            'pre_cap_candidate_ref': actual['pre_cap_candidate_ref'],
            'reviewed_by': 'root', 'reviewed_utc': datetime.now(timezone.utc).isoformat(),
            'review_scope': 'Root reviewed input guards, source/publication/closure/cap/continuity joins, generated document logic, exact seven graph/history paths, exclusive writes, postwrite validation and campaign lock. Actual positive read-only plan passed. Preserve prior candidate bytes. Caps stay9/7/7/6, shared231/global15584, all earlier charges retained. No cloud call, native rebuild or query authorized by this decision alone.'}
for flag in ('campaign_admission', 'deployment_authorized', 'query_invoked', 'scientific_qualification_reuse',
             'cloud_calls_authorized', 'dispatch_authorized'):
    decision[flag] = False
target = HERE / 'root-decision-v1.json'
raw = issuer.canonical(decision)
with target.open('xb') as stream:
    stream.write(raw)
manifest, parsed_ref = issuer.load_input_manifest(manifest_ref['path'], manifest_ref['sha256'])
graph = issuer.derive_graph(manifest, parsed_ref)
issuer.validate_root_decision(issuer.ROOT_DECISION_REL, hashlib.sha256(raw).hexdigest(), graph)
print(json.dumps({'root_decision_ref': issuer.ref(issuer.ROOT_DECISION_REL, raw),
                  'input_manifest_ref': manifest_ref, 'allowed_write_paths': decision['allowed_write_paths']}))
