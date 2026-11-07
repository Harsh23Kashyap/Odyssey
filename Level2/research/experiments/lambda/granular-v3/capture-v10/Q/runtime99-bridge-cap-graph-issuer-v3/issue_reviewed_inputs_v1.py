"""Bind the completed V5 source closure to the reviewed bridge input surface."""
import hashlib
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
issuer_path = HERE / 'issue_graph_v3_candidate.py'
assert hashlib.sha256(issuer_path.read_bytes()).hexdigest() == 'e8f4499b5fbb74de17f52979ce1653d077fb42bd2a531f75c94f58831c680ff5'
spec = importlib.util.spec_from_file_location('root_reviewed_bridge_issuer_v3', issuer_path)
issuer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(issuer)
draft_path = HERE / 'issuer-input-manifest-draft-v1.json'
draft = draft_path.read_bytes()
assert hashlib.sha256(draft).hexdigest() == '541bfe2a1146dcb9663025513964945f0c8e7021ae1b2163e61ee7a646e1f380'
value = json.loads(draft)
closure_path = 'Q/runtime99-source-delta-v1/composite-remote-closure-v6-candidate.json'
review_path = 'Q/runtime99-source-delta-v1/package-v5-preservation-candidate/root-s3-preservation-review-v5.json'
closure_raw = issuer.read_bytes(closure_path, 2 * 1024 * 1024)
review_raw = issuer.read_bytes(review_path, 512 * 1024)
assert hashlib.sha256(closure_raw).hexdigest() == '4015d1d07dd2d9e268a596985e293d787c5f0f4bab455017fec5d31fb451b828'
assert hashlib.sha256(review_raw).hexdigest() == 'd4367466c79c787433343ff9b38e2941098442eaf877df034a09d7af46b959ab'
value['status'] = 'V5_SOURCE_PACKAGE_CLOSURE_VERIFIED_NOT_ADMISSION'
value['source_package_closure'].update(status=value['status'], closure_ref=issuer.ref(closure_path, closure_raw),
                                       root_review_ref=issuer.ref(review_path, review_raw))
value.update(reviewed_by='root', reviewed_utc=datetime.now(timezone.utc).isoformat(),
             review_scope='Root verified actual V5 six-object full readback, independent 76/80/33-member audit, exact published source/build, owner caps and unchanged runtime37 continuity. This approves only this input binding and read-only graph preparation; a separately pinned root decision is required for writes.')
path = HERE / 'issuer-input-manifest-v1.json'
with path.open('xb') as stream:
    stream.write(issuer.canonical(value))
manifest_ref = issuer.ref(str(path.relative_to(ROOT)), path.read_bytes())
plan = issuer.run_readonly_plan(manifest_ref['path'], manifest_ref['sha256'])
assert plan['writes_performed'] is False
assert plan['status'] == 'READ_ONLY_PLAN_ROOT_DECISION_REQUIRED'
with (HERE / 'root-readonly-plan-v1.json').open('xb') as stream:
    stream.write(issuer.canonical(plan))
print(json.dumps({'status': plan['status'], 'input_manifest_ref': manifest_ref,
                  'write_paths': plan['allowed_write_paths'], 'writes_performed': False}))
