"""Preserve owner-approved cap scope while updating exact controller source pins."""
import ast,hashlib,json
from pathlib import Path
r=Path(__file__).resolve().parents[1];b=r/'Q/runtime99-cohort-observer-transition-v1'
p=b/'source-contract-candidate-v6/staged/python/readiness_cell_cap_extension.py'
raw=p.read_bytes();tree=ast.parse(raw)
values={n.targets[0].id:ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id in ('TRI_EXPECTED_SOURCE_PINS','TRI_EXPECTED_SCOPE')}
prior=r/'evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v5.json'
doc=json.loads(prior.read_bytes());assert doc['schema']=='readiness-cell-cap-extension-three-cell-candidate-v5'
assert doc['status']=='OWNER_APPROVED_ROOT_REVIEW_PENDING' and doc['campaign_admission'] is False and doc['deployment_authorized'] is False
assert doc['scope']==values['TRI_EXPECTED_SCOPE']
new=dict(doc);new['schema']='readiness-cell-cap-extension-three-cell-candidate-v6';new['source_pins']=values['TRI_EXPECTED_SOURCE_PINS']
out=b/'cap-bootstrap-v1';out.mkdir(exist_ok=False)
(out/'candidate-v6.json').write_text(json.dumps(new,indent=2,sort_keys=True)+'\n')
def ref(p):
 x=p.read_bytes();return {'path':str(p.relative_to(r)),'bytes':len(x),'sha256':hashlib.sha256(x).hexdigest()}
result={'status':'EXACT_OWNER_APPROVED_SCOPE_BOOTSTRAP_NOT_ACTIVE','prior_ref':ref(prior),'candidate_ref':ref(out/'candidate-v6.json'),'staged_cap_module_ref':ref(p),'changed_fields':['schema','source_pins'],'campaign_admission':False,'deployment_authorized':False,'query_invoked':False}
(out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
