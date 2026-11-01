"""Synthetic historical proof metadata, NOT source/native verification or admission."""
import copy,hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
s=importlib.util.spec_from_file_location('four_canonical_contract',Path(__file__).with_name('renewal_contract.py'));c=importlib.util.module_from_spec(s);s.loader.exec_module(c)
class Historical(unittest.TestCase):
 def fixture(self,root):
  def put(name,v):
   p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((json.dumps(v,sort_keys=True)+'\n').encode());return {'path':name,'bytes':p.stat().st_size,'sha256':c.sha(p)}
  inv=put('evidence/qualification/inventory.json',{});pointer=put('evidence/qualification/pointer.json',{});review=put('evidence/qualification/review.json',{});plan={'bundle_inventory_ref':inv,'genuine_pointer_ref':pointer,'genuine_source_review_ref':review};context={'bound_plan':'evidence/qualification/bound.json','bound_plan_sha256':'b'*64}
  raw=put('evidence/qualification/raw.json',{'synthetic':True});mapping=put('evidence/qualification/map.json',{'synthetic':True});artifact=put('evidence/qualification/derived.json',{'status':'DERIVED_PROJECTED_NATIVE_EQUALITY_NOT_INSTALLED_QUALIFICATION','native_input_count':24413,'native_inputs_equal':True,'two_fresh_passes':True,'bound_plan_sha256':'b'*64,'composition_inventory_ref':inv,'staged_pointer_ref':pointer,'source_review_ref':review,'raw_result_ref':raw,'native_map_ref':mapping})
  base='evidence/actions/'+'c'*32;argv=['/expired/uv/python','-B',str(root/c.PIPELINE/'validate.py'),'--bound-plan',context['bound_plan'],'--bound-plan-sha256',context['bound_plan_sha256']]
  stdout=put(base+'/native-proof.stdout.log',{});stderr=put(base+'/native-proof.stderr.log',{})
  put(base+'/started.json',{'argv':argv});put(base+'/native-proof-started.json',{'argv':argv});put(base+'/native-proof-exit.json',{'argv':argv,'exit_code':0,'stdout_sha256':stdout['sha256'],'stderr_sha256':stderr['sha256']})
  tr=put(base+'/terminal.json',{'schema_version':3,'status':'SUCCEEDED','operation':'worker-role-projected-native-equality','exit_code':0,'argv':argv,'outputs':[artifact,raw,mapping]});descriptor=put('evidence/qualification/descriptor.json',{'composition_inventory_ref':inv,'staged_pointer_ref':pointer,'action_terminal_ref':tr,'proof_artifact_ref':artifact});context['descriptor_ref']=descriptor;return put,context,plan,tr,artifact
 def test_actual_emission_format_original_interpreter_need_not_exist(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();_,context,plan,_,_=self.fixture(root);self.assertEqual(c.verify_historical_projection(root,context,plan)['native_input_count'],24413)
 def test_wrong_subject_count_output_and_child_exit_refuse(self):
  for mode in ('subject','count','output','child'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve();put,context,plan,tr,ar=self.fixture(root)
    if mode=='subject':plan['genuine_pointer_ref']={}
    elif mode=='count':
     value=json.loads((root/ar['path']).read_bytes());value['native_input_count']=25;new=put(ar['path'],value);desc=json.loads((root/context['descriptor_ref']['path']).read_bytes());desc['proof_artifact_ref']=new;context['descriptor_ref']=put(context['descriptor_ref']['path'],desc)
    elif mode=='output':
     value=json.loads((root/tr['path']).read_bytes());value['outputs']=[];new=put(tr['path'],value);desc=json.loads((root/context['descriptor_ref']['path']).read_bytes());desc['action_terminal_ref']=new;context['descriptor_ref']=put(context['descriptor_ref']['path'],desc)
    else:
     path=Path(tr['path']).parent/'native-proof-exit.json';value=json.loads((root/path).read_bytes());value['exit_code']=1;put(str(path),value)
    with self.assertRaises(ValueError):c.verify_historical_projection(root,context,plan)
if __name__=='__main__':unittest.main()
