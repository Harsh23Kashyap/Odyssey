"""Real strict resolver on synthetic78rows/review docs. No real approval/proof."""
import copy,hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import subjects,install_context,run_proof
class Authority(unittest.TestCase):
 def fixture(self,root):
  here=root/'packet';here.mkdir()
  def put(name,value):
   p=root/name;p.parent.mkdir(parents=True,exist_ok=True);raw=value if isinstance(value,bytes)else(json.dumps(value,sort_keys=True)+'\n').encode();p.write_bytes(raw);return {'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
  required=['python/worker_roles.py','python/calibration_epoch_admission.py','python/calibration_epoch_auditor_contract.json','python/controller.py','python/model_production_adapter/runtime/adapter-pins.json','python/platform_logs.py','python/calibration_epoch_runtime_binding.json',*subjects.LOGICAL]
  names=list(dict.fromkeys(required));names+=[f'python/synthetic{i}.py'for i in range(78-len(names))];rows=[]
  for name in names:
   before=put(name,{'runtime_identity':{'synthetic':True}}if name.endswith('runtime_binding.json')else('original:'+name).encode());candidate=put('payload/'+Path(name).name,('reviewed-after:'+name).encode())if name in required[:6]else before
   rows.append({'active_path':name,'before_ref':before,'candidate_ref':candidate})
  managed={r['active_path']:r['candidate_ref']['sha256']for r in rows if r['active_path']!='python/calibration_epoch_auditor_contract.json'};managed=dict(list(managed.items())[:64]);contract=put('payload/calibration_epoch_auditor_contract.json',{'managed_source_hashes':managed});next(r for r in rows if r['active_path']=='python/calibration_epoch_auditor_contract.json')['candidate_ref']=contract
  comp={'source_operation_count':6,'with_pointer_operations':7,'source_files':rows,'baseline_source_freeze_ref':put('evidence/source/freeze.json',{}),'baseline_build_ref':put('evidence/build/manifest.json',{}),'baseline_pointer_ref':put('python/calibration_epoch_auditor_review.json',{}),'historical_review_ref':put('evidence/qualification/old-review.json',{}),'controller_only_dependency_refs':[]};cr=put('packet/composition.json',comp);tools={n:put('packet/'+n,b'synthetictool')for n in subjects.TOOLS};ir=put('packet/inventory.json',{'files':[cr,*tools.values()]})
  rr=put('evidence/qualification/new-review.json',{'status':'BOUNDED_GO_FOR_CALIBRATION_EPOCH_AUDITOR_SOURCE_COMPATIBILITY_NOT_CLOUD_ADMISSION','source_contract_ref':dict(contract,path='python/calibration_epoch_auditor_contract.json'),'source_inventory_ref':ir,'managed_source_hashes':managed,'controller_only_dependency_refs':[]});pr=put('evidence/qualification/new-pointer.json',{'review_ref':rr});xr=put('evidence/qualification/parser.json',{'schema':'FINITE_SOURCE_PARSER_REVIEW_V1','status':'GO_SOURCE_ONLY','findings':[],'test_result':{'exit_code':0},'candidate_inventory_sha256':ir['sha256'],'contract_sha256':contract['sha256'],'review_ref':rr,'pointer_ref':pr})
  plan={key:comp[key]for key in ('baseline_source_freeze_ref','baseline_build_ref','baseline_pointer_ref','historical_review_ref','controller_only_dependency_refs')};plan.update(bundle_inventory_ref=ir,candidate_source_rows=[{'expected_active_path':r['active_path'],'candidate_ref':r['candidate_ref']}for r in rows],changed_source_rows=[{'target':r['active_path'],'before_ref':r['before_ref'],'after_ref':r['candidate_ref']}for r in rows if r['candidate_ref']!=r['before_ref']],tool_refs=tools,genuine_source_review_ref=rr,genuine_pointer_ref=pr,independent_parser_ref=xr,runtime_identity={'synthetic':True},output_directory='evidence/qualification/worker-role-timing-platform-bound-contexts/fixture/proof')
  return here,cr,plan,put
 def test_positive_all78_and_exact_three(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();here,cr,p,_=self.fixture(root)
   with patch.object(subjects,'HERE',here),patch.object(subjects,'COMPOSITION_SHA',cr['sha256']):self.assertEqual(len(subjects.resolve_composition(root,p)['source_files']),78)
 def test_rehashed_bound_swap_missing_extra_before_tool_parser_refuse_all_consumers(self):
  for mode in ('after','before','missing','extra','candidate','tools','parser','pointer'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve();here,cr,p,put=self.fixture(root);bad=copy.deepcopy(p)
    if mode=='after':bad['changed_source_rows'][0]['after_ref']=put('payload/foreign.py',b'foreign')
    elif mode=='before':bad['changed_source_rows'][0]['before_ref']=bad['changed_source_rows'][1]['before_ref']
    elif mode=='missing':bad['candidate_source_rows'].pop()
    elif mode=='extra':bad['changed_source_rows'].append(bad['changed_source_rows'][0])
    elif mode=='candidate':bad['candidate_source_rows'][0]['candidate_ref']=put('payload/other.py',b'other')
    elif mode=='tools':bad['tool_refs'].pop('validate.py')
    elif mode=='parser':bad['independent_parser_ref']=put('evidence/qualification/fakeparser.json',{})
    else:bad['genuine_pointer_ref']=put('evidence/qualification/fakepointer.json',{})
    br=put('evidence/qualification/worker-role-timing-platform-bound-contexts/fixture/bound-plan.json',bad)
    with patch.object(subjects,'HERE',here),patch.object(subjects,'COMPOSITION_SHA',cr['sha256']):
     subjects.configure_bound(br['path'],br['sha256'])
     with self.assertRaises(ValueError):subjects.load_bound(root) # even with attacker-rehashed bound SHA
     with patch.object(install_context,'configure_bound'),patch.object(install_context,'load_bound',return_value=bad):
      with self.assertRaises(ValueError):install_context.authority(root,br['path'],br['sha256'],{})
     with patch.object(run_proof,'ROOT',root):
      with self.assertRaises(ValueError):run_proof.derive(bad,{}, {}) # direct proof call cannot skip the sharedjoin
      with patch.object(run_proof,'configure_bound'),patch.object(run_proof,'load_bound',return_value=bad):
       with self.assertRaises(ValueError):run_proof.descriptor('fixture','a'*64,{}) # direct describe cannot skip it either
if __name__=='__main__':unittest.main()
class CounterRefusal(unittest.TestCase):
 def test_rehashed_stale_authority_metadata_refused(self):
  for field,value in [('source_operation_count',3),('with_pointer_operations',4)]:
   with self.subTest(field=field),tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve();here,cr,plan,put=Authority().fixture(root)
    comp=json.loads((root/cr['path']).read_bytes());comp[field]=value;newcr=put(cr['path'],comp)
    inventory=json.loads((here/'inventory.json').read_bytes());inventory['files'][0]=newcr;plan['bundle_inventory_ref']=put('packet/inventory.json',inventory)
    with patch.object(subjects,'HERE',here),patch.object(subjects,'COMPOSITION_SHA',newcr['sha256']):
     with self.assertRaisesRegex(ValueError,'EXACT_OPERATION_METADATA_COUNTERS'):subjects.resolve_composition(root,plan)
