"""Root review of exact missing-fixture repair and finite hosted recipe."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json
here=Path(__file__).resolve().parent;root=here.parents[2];repo=root.parents[5]
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
assert sha(here/'root-execution-review-DRAFT-v1.json')=='ff1ca2cde088ca86543c3e34ad0f924aab01fb54a579ac087afef2982ae897e1'
assert sha(here/'hosted_w_driver_v5.py')=='93c3fcded4c67aeee90b1f29a6c714f0d9c657e627e0e7415f65d46a7da3e11f'
assert sha(here/'inputs-v5.json')=='86e1551aa1a6e7d47ab3bede31df5ae5324d186c323bbdfb049b7df2143ac0ce'
assert sha(here/'recursive-contract-and-review-sparse-audit-v1.json')=='6e59b055b1d84a701a296de4d3fcf9305047f38e5ce0682a370d73b7b3abe524'
r=json.loads((here/'root-execution-review-DRAFT-v1.json').read_bytes())
assert len(r['files'])==90
for row in r['files']:
 p=root/row['path'];assert p.is_file() and not p.is_symlink(),str(p)
 assert p.stat().st_size==row['bytes'] and sha(p)==row['sha256'],str(p)
c=json.loads((here/'inputs-v5.json').read_bytes());old=json.loads((here.parent/'current-output-w-hosted-v4/inputs-v4.json').read_bytes())
assert c['approved_native_override_shas']==old['approved_native_override_shas'] and c['source_overrides']==old['source_overrides']
assert c['expected_source_members']==24464 and len(c['source_additions'])==6
workflow=repo/'.github/workflows/edinburgh-granular-v3-output-w-native-v5.yml'
assert not workflow.exists()
candidate=here/'workflow-candidate-v1.yml';assert sha(candidate)==r['workflow_sha256']
assert '/tmp:rw,nosuid,nodev,size=2g' in (here/'hosted_w_driver_v5.py').read_text()
r.update(status=r.pop('required_root_status'),reviewed_by='root',reviewed_utc=datetime.now(timezone.utc).isoformat(),secret_setup_allowed=True,root_reviewed_driver_v4_to_v5_diff=True,actual_git_sparse_preflight_passed=False,root_review_scope='Exact three missing compile-time fixture references, unchanged production Rust; before-download and materialized include checks; native bootstrap and auxiliary tests before build; compiled ELF preservation before packaging; 2 GiB local tmpfs with unchanged total RAM/swap/CPU/PID and strict storage guard. One hosted build plus local functional job only. Actual Git sparse preflight is required before push. No Lambda deployment or dispatch.',source_materialized=False,query_invoked=False,reserve_opened=False)
with workflow.open('xb') as f:f.write(candidate.read_bytes())
with (here/'root-execution-review-v1.json').open('x') as f:f.write(json.dumps(r,indent=2,sort_keys=True)+'\n')
print(json.dumps({'review_sha256':sha(here/'root-execution-review-v1.json'),'files_verified':90,'workflow_sha256':sha(workflow),'hosted_launch_limit':1,'push_allowed_before_actual_sparse_positive':False,'lambda_authorized':False}))
