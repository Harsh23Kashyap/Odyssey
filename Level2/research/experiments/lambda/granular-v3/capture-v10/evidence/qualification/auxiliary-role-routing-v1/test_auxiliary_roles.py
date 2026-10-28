import copy
import json
import tempfile
import unittest
from pathlib import Path
import auxiliary_roles as a

class Routing(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);(self.root/'config').mkdir()
  self.template={'template_id':'T01','sql':'SELECT 1','sql_sha256':__import__('hashlib').sha256(b'SELECT 1').hexdigest(),'sink':'streaming_validate'}
  self.cells=[{'cell_id':f'T{i:03}-m{m}','template_id':'T01','memory_mb':m,'scale_factor':1,'target_partitions':1} for i in range(56) for m in (1769,10240)]
  self.w={'operator_cells':self.cells,'operator_templates':[self.template],'output_cells':[{'cell_id':'W1'}]};(self.root/'config/workloads.json').write_text(json.dumps(self.w))
  self.identity={k:k for k in ('source_freeze_sha256','build_manifest_sha256','package_sha256','telemetry_layer_sha256')}
  self.output={'role':'output','manifest_sha256':'wsha','manifest':self.identity,'functions':{1769:{'arn':'low'},10240:{'arn':'high'}}}
  def put(name,value):
   p=self.root/name;p.write_text(json.dumps(value));return {'path':name,'sha256':a.sha(p)}
  self.put=put
  witness=put('witness.json',{'synthetic':True})
  q=put('qualification.json',{'status':'PASSED_LOCAL_AUXILIARY_PREQUALIFICATION','shared_worker_identity':self.identity,'claims':{'bounded_digest_witness':True,'local_t_fixture_witness':True,'aws_t_tested':False,'aws_w_tested':False},'evidence':[witness]})
  rows=[]
  for i,c in enumerate(self.cells):
   p=put(f'p{i}.json',{'cell':{**c,'template':self.template},'sql_sha256':self.template['sql_sha256'],'query_executed':False})
   r=put(f'r{i}.json',{'identity':'T01','scale_factor':1,'sql_sha256':self.template['sql_sha256'],'digest':{'rows':1}})
   rows.append({'cell_id':c['cell_id'],'cell':c,'template':self.template,'preinvoke_plan':p,'reference':r})
  self.m={'schema_version':1,'status':'QUALIFIED_AUXILIARY_T_ROLE','main_identity':{'main':'unchanged'},'output_role_manifest_sha256':'wsha','shared_worker_identity':self.identity,'scope':{'kind':'exact_operator_cells','cells':sorted(c['cell_id'] for c in self.cells)},'workloads_sha256':a.sha(self.root/'config/workloads.json'),'qualification':q,'cells':rows}
 def tearDown(self):self.temp.cleanup()
 def load(self):return a.load_t_role(self.root,self.put('manifest.json',self.m),self.w,{'main':'unchanged'},self.output)
 def test_exact_scope_and_request(self):
  role=self.load();c=self.cells[0];before=copy.deepcopy(c)
  selected=a.select_auxiliary_role('auxiliary',c,self.w,{},self.output,role,lambda *args:None)
  self.assertEqual(selected['role'],'auxiliary_t');self.assertEqual(c,before);self.assertIsNone(selected['fixture'])
 def test_nonaux_and_w_preserve_original_selector(self):
  calls=[];sentinel=object()
  def original(*args):calls.append(args);return sentinel
  for block,cell,out in [('discovery',{'cell_id':'Q1'},None),('auxiliary',{'cell_id':'W1'},self.output)]:
   self.assertIs(a.select_auxiliary_role(block,cell,self.w,{},self.output,None,original),sentinel);self.assertIs(calls[-1][-1],out)
 def test_pending_source_plan_reference_and_scope_reject(self):
  for mutate in [lambda m:m.update(status='PENDING'),lambda m:m['shared_worker_identity'].update(package_sha256='bad'),lambda m:m['cells'].pop(),lambda m:m['cells'][0]['cell'].update(memory_mb=3072)]:
   old=copy.deepcopy(self.m);mutate(self.m)
   with self.assertRaises(ValueError):self.load()
   self.m=old
  (self.root/'p0.json').write_text('{}')
  with self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):self.load()
 def test_unqualified_t_no_main_fallback(self):
  with self.assertRaisesRegex(ValueError,'T_ROLE_NOT_QUALIFIED'):a.select_auxiliary_role('auxiliary',self.cells[0],self.w,{},self.output,None,lambda *args:self.fail('fallback'))
if __name__=='__main__':unittest.main()
