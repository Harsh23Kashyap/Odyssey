"""Record root source review of the minimal alias and supplemental-closure candidate."""
import hashlib,json,ast
from pathlib import Path
root=Path(__file__).resolve().parents[1];base=root/'Q/run-until-qualification-backend-candidate-v4'
p=base/'python/campaign.py';raw=p.read_bytes();expected='3f399d47dc3f145b14c86ba356fa26595104b49ee886edf2b07993580e7380ec';assert hashlib.sha256(raw).hexdigest()==expected
m=json.loads((base/'manifest-v4.json').read_text());v=json.loads((base/'production-tests/validation.json').read_text());assert v['candidate_source_sha256']==expected and v['status']=='PASSED' and v['exit_code']==0
for path,ref in m['staged_tests'].items():assert hashlib.sha256((root/ref['candidate_path']).read_bytes()).hexdigest()==ref['sha256']
old=ast.parse((root/'evidence/source/objects/3e65a33fa6f0d8795ae8c1909d1ae5764afbf10bd3c1061edb3b671f59a9ba7a').read_bytes());new=ast.parse(raw)
def dispatch_without_close(tree):
 fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='dispatch')
 fn.body=[n for n in fn.body if not(isinstance(n,ast.If) and ast.unparse(n.test)=="command == 'close'")]
 return ast.dump(fn,include_attributes=False)
assert dispatch_without_close(old)==dispatch_without_close(new)
a=json.loads((root/'evidence/actions/a601e37fc56d472c8b1c74d2741a0573/terminal.json').read_text());assert a['status']=='SUCCEEDED' and a['exit_code']==0
out=base/'root-review-v1';out.mkdir(exist_ok=False)
r={'status':'SOURCE_REVIEWED_FOR_MERGED_OFFLINE_QUALIFICATION_NOT_ADMISSION','candidate_ref':{'path':str(p.relative_to(root)),'bytes':len(raw),'sha256':expected},'focused_validation_ref':{'path':str((base/'production-tests/validation.json').relative_to(root)),'sha256':hashlib.sha256((base/'production-tests/validation.json').read_bytes()).hexdigest()},'reviewed_contracts':['Historical stress proof unchanged and reused before redundant alias child','Full current and historical qualification return regression coverage','Direct dispatch other than close is AST-identical to original frozen backend','Exact public-Q file selector is mandatory for closure and is bound to receipt and manifest','Missing, altered, unsafe, broad or symlink selector rows refuse closure','Cached close revalidates declared index and current Q bytes','Existing non-reserve pending checks and reserve integrity-only skip remain intact','Finite control-plane index limits accommodate known source archives and do not change telemetry resource limits'],'deployment_or_dispatch_authorized':False,'installation':False,'gate_written':False,'remaining':['Combined source-gate/bridge/cap integration review','Full offline verification and exact source closure','Actual supplemental Q index inventory and coverage audit before close']}
(out/'review.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
