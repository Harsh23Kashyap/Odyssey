cat >/tmp/prepare_W_v5_review.py <<'PY'
from pathlib import Path
import sys,json,hashlib
C=Path('Level2/research/experiments/lambda/granular-v3/capture-v10').resolve();sys.path.insert(0,str(C/'python'));import actions
N=C/'evidence/qualification/current-output-w-hosted-v5';O=C/'evidence/qualification/current-output-w-hosted-v4'
def enc(x):return(json.dumps(x,indent=2,sort_keys=True)+'\n').encode()
def ref(p):return {'path':str(p.relative_to(C)),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
def f(rd):
 c=json.loads((N/'inputs-v5.json').read_bytes());old=json.loads((O/'root-execution-review-v5.json').read_bytes());rows={x['path']:x for x in old['files']}
 def walk(x):
  if isinstance(x,dict):
   if {'path','bytes','sha256'}<=x.keys():rows[x['path']]=x;return
   for child in x.values():walk(child)
  elif isinstance(x,list):
   for child in x:walk(child)
 walk({k:v for k,v in c.items()if k!='fixture_source_refs'})
 for p in N.rglob('*'):
  if p.is_file()and p.suffix in ('.py','.json','.yml')and p.name not in ('root-execution-review-DRAFT-v1.json','recursive-contract-and-review-sparse-audit-v1.json'):rows[str(p.relative_to(C))]=ref(p)
 workflow=(N/'workflow-candidate-v1.yml').read_text();segments=workflow.split('sparse-checkout: |')[1:];assert len(segments)==2;prefix='Level2/research/experiments/lambda/granular-v3/capture-v10/';coverage=[]
 for row in rows.values():
  p=C/row['path'];assert ref(p)['sha256']==row['sha256']and p.stat().st_size==row['bytes']
  for i,seg in enumerate(segments):
   patterns=[line.strip()[1:]for line in seg.splitlines()if line.strip().startswith('/')];target=prefix+row['path'];assert any(target==x or(x.endswith('/')and target.startswith(x))for x in patterns),(row['path'],i)
  coverage.append(row)
 audit={'schema':'W-v5-recursive-contract-and-review-sparse-coverage-v1','status':'ALL_ACTUAL_REFS_PINNED_AND_BOTH_SPARSE_SETS_COVERED_STATIC_ONLY','files':sorted(coverage,key=lambda x:x['path']),'count':len(coverage),'actual_Git_sparse_preflight':'REQUIRED_AFTER_ROOT_REVIEW_AND_COMMIT_BEFORE_PUSH','prior_actual_failed_run':'42251752090'};(N/'recursive-contract-and-review-sparse-audit-v1.json').write_bytes(enc(audit))
 r=dict(old);r.update(schema='complete-current-W-v5-hosted-root-review-v1',status='DRAFT_NOT_APPROVED',required_root_status='ROOT_APPROVED_COMPLETE_CURRENT_OUTPUT_W_V5_BUILD_AND_FUNCTIONAL_TESTS',contract_sha256=ref(N/'inputs-v5.json')['sha256'],driver_sha256=ref(N/'hosted_w_driver_v5.py')['sha256'],workflow_sha256=ref(N/'workflow-candidate-v1.yml')['sha256'],files=sorted(rows.values(),key=lambda x:x['path']),reviewed_by=None,reviewed_utc=None,prior_root_review_sha256=ref(O/'root-execution-review-v5.json')['sha256'],all_recursive_contract_refs_audit_sha256=ref(N/'recursive-contract-and-review-sparse-audit-v1.json')['sha256'],correction_scope='Exactly3 original reference JSON source additions; unchanged Rust; pre-download/materialized include_bytes guards; both native test commands before worker build; retained compiled ELF before packaging; tmpfs2GiB with unchanged2GiB totalRAM/swap and2CPU96PID.',offline_tests=6,offline_test_action_id='3cba3e8bf6114b549fc018a1f3154543',expected_source_members=24464,prior_preflight_failed_run='42251752090',secret_setup_allowed=False,actual_native_tests_required_before_worker_build=['output_fixture_interface_','auxiliary::tests::'],hosting_tmpfs_bytes=2*1024**3,hosting_RAM_and_swap_bytes=2*1024**3,qualification_scope='LOCAL_FUNCTIONAL_NOT_LAMBDA_MEMORY_OR_PERFORMANCE');(N/'root-execution-review-DRAFT-v1.json').write_bytes(enc(r));return {'review_ref':ref(N/'root-execution-review-DRAFT-v1.json'),'audit_ref':ref(N/'recursive-contract-and-review-sparse-audit-v1.json'),'count':len(rows),'root_approved':False}
print(actions.run_action(C,'prepare-finite-W-v5-review-draft-and-all-ref-sparse-audit',['prepare-review'],f,inputs=[],why='Exact recursive contract and proposed root-review files rehashed and covered by both sparse sets; root approval/Git sparse positive still required.'))
PY
python3 -B /tmp/prepare_W_v5_review.py