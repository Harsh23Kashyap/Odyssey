"""Complete mixed-parent orchestration; native issuer seams remain mocked."""
import ast,copy,json,tempfile,unittest
from pathlib import Path
import sys
H=Path(__file__).resolve().parent;sys.path[:0]=[str(H/'candidate/python'),str(H.parents[2]/'python')]
from model_production_adapter.population_assembler import *
import test_assembler
HERE=Path(__file__).resolve().parent
class Mixed(unittest.TestCase):
 def test_complete_parent_manifest_keeps_both_roles_and_required_fields(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();kw,r,d,t=test_assembler.Assembler().fixture(root)
   def put(name,obj):
    p=root/name;p.write_bytes(canonical(obj));return reference(root,p)
   d.update(block='auxiliary',cell_id='T01');t.update(block='auxiliary',cell_id='T01');r.update(block='auxiliary',cell_id='T01');request=json.loads(read(root,kw['attempt_inputs']['a']['request']));request.update(block='auxiliary',cell_id='T01');req=put('request.json',request);d.update(request_path=req['path'],request_sha256=req['sha256']);kw['attempt_inputs']['a']['request']=req
   wd=copy.deepcopy(d);wt=copy.deepcopy(t);wr=copy.deepcopy(r)
   for x in (wd,wt,wr):x.update(attempt_id='w',cell_id='W01')
   wreq=dict(request,attempt_id='w',cell_id='W01');ref=put('wrequest.json',wreq);wd.update(request_path=ref['path'],request_sha256=ref['sha256']);kw['attempt_inputs']['w']=copy.deepcopy(kw['attempt_inputs']['a']);kw['attempt_inputs']['w']['request']=ref
   ledger=root/'ledger.jsonl';ledger.write_bytes(b''.join(canonical(x) for x in (d,t,wd,wt)));lr=reference(root,ledger);kw['artifacts']['ledger']=lr
   for x in (r,wr):x['source_sha256']=lr['sha256']
   def export(block,path):
    path.parent.mkdir();path.write_bytes(canonical(r)+canonical(wr));cells=path.with_suffix('.cells.json');cells.write_bytes(canonical({'source_sha256':lr['sha256'],'cells':{}}));return {'records':reference(root,path),'feasibility':reference(root,cells)}
   kw.update(block='auxiliary',exporter=export,auxiliary_manifest={'scope':'T_OPERATOR_TARGETS_ONLY','parent_main_identity':{'main':'bound'},'related_query_ids':{'T01':['Q1']},'artifacts':{k:put(k+'.json',{'bound':k}) for k in ('T_role','T_parent_validation','T_catalog','T_descriptors','W_role')}})
   value=assemble(root,**kw);self.assertEqual(set(value['attempts']),{'a','w'});self.assertEqual(value['scope'],'T_OPERATOR_TARGETS_ONLY');self.assertTrue(set(kw['auxiliary_manifest']['artifacts'])<=set(value['artifacts']))
 def test_actual_candidate_role_predicate_binds_distinct_packages(self):
  # Execute the actual AST predicate from the staged verify_authority branch.
  source=ast.parse((HERE/'candidate/python/model_production_adapter/pipeline.py').read_text());fn=next(x for x in source.body if isinstance(x,ast.FunctionDef) and x.name=='verify_authority');branch=next(x for x in ast.walk(fn) if isinstance(x,ast.Call) and any(isinstance(a,ast.Constant) and a.value=='T_ACTUAL_DEPLOYMENT_ROLE' for a in x.args));predicate=compile(ast.Expression(branch.args[0]),'<actual-candidate-role-check>','eval')
  context={'W_ref':{'sha256':'w-role'},'role_sha256':'t-role','W_manifest':{'package_sha256':'w-package'},'role':{'shared_worker_identity':{'package_sha256':'t-package'}}}
  for cell,role,manifest,package in [('W01','output','w-role','w-package'),('T01','auxiliary_t','t-role','t-package')]:
   env={'record':{'cell_id':cell},'deployed':{'role':role,'role_manifest_sha256':manifest,'package_sha256':package},'auxiliary_context':context};self.assertTrue(eval(predicate,{},env));env['deployed']['package_sha256']='wrong';self.assertFalse(eval(predicate,{},env))
if __name__=='__main__':unittest.main()
