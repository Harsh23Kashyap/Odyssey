from pathlib import Path
import importlib.util,json,hashlib
r=Path.cwd(); base=r/'evidence/qualification/output-role-deploy-executor-v2'; issuer=r/'evidence/qualification/output-only-deployment-v2/deployment-plan-windowed-v5/output_role_deployment.py'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(issuer)=='2901e74e3e3ae4d6955e882fade70e5652bfa69de192433fb8240b17c77f041d'
spec=importlib.util.spec_from_file_location('root_output_issuer',issuer);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def save(p,v):
 with p.open('x') as f:json.dump(v,f,sort_keys=True,indent=2);f.write('\n')
def ref(p):return {'path':str(p.relative_to(r)),'sha256':sha(p)}
linux=r/m.LINUX_REL;review=r/'evidence/qualification/output-only-deployment-v2/deployment-plan-windowed-v4/root-linux-review-r1.json'
assert sha(review)=='11dac7c067adae128851c9717a376c64c9c47e1da5eae04c7ade0442e0c493c7'
data=m.load_output_inputs(r);proof=m._linux_proof(r,linux,review,data)
plan=base/'root-plan-r1.json';save(plan,m.make_plan(r))
approval={'status':'ROOT_REVIEWED_OUTPUT_DEPLOYMENT_APPLY','issuer_sha256':sha(issuer),'plan':ref(plan),'linux_evidence_marker':ref(linux/'summary.json'),'linux_review':ref(review),'scope':'CREATE_TWO_OUTPUT_FUNCTIONS_ONLY_NO_INVOKE_NO_MAIN_ADMISSION','review_basis':'Exact local Linux six positive and five negative cases; pinned source package and helper; raw AWS layer shape validation; create-only executor independent review. No performance or Lambda memory claim.'}
save(base/'root-approval-r1.json',approval)
print(json.dumps({'status':'ROOT_OFFLINE_APPROVAL_PREPARED','approval':ref(base/'root-approval-r1.json'),'linux_proof_status':proof.get('status'),'aws_calls':0},sort_keys=True))
