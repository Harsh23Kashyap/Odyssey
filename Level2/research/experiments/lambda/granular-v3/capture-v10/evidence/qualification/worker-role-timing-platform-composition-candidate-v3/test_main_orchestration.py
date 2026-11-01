"""Actual main + strict metadata resolver/guard. Expensive source/maps are synthetic seams."""
import contextlib,hashlib,io,json,os,subprocess,sys,tempfile,types,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
import validate as v,subjects,guard
from test_authority_join import Authority
H=Path(__file__).resolve().parent;REAL=H.parents[2]
def child(mode):
 with tempfile.TemporaryDirectory()as t:
  root=Path(t).resolve();here,cr,plan,put=Authority().fixture(root)
  # Reseal genuine-format temporary authority graph after adding tiny ZIP/build fixtures.
  def z(name,files):
   p=root/name;p.parent.mkdir(parents=True,exist_ok=True)
   with zipfile.ZipFile(p,'w')as f:
    for k,val in files.items():f.writestr(k,val)
   return name,hashlib.sha256(p.read_bytes()).hexdigest()
  wp,wh=z('evidence/build/worker.zip',{'bootstrap':b'b'});lp,lh=z('evidence/build/layer.zip',{'extensions/granular-telemetry':b'l','granular-telemetry/telemetry-extension':b'e','granular-telemetry/musl-COPYRIGHT.txt':b'c'})
  build={'worker_package_path':wp,'telemetry_layer_path':lp,'package_sha256':wh,'telemetry_layer_sha256':lh,**{k:hashlib.sha256(val).hexdigest()for k,val in [('bootstrap_sha256',b'b'),('launcher_sha256',b'l'),('extension_sha256',b'e'),('launcher_license_sha256',b'c')]}}
  comp=json.loads((root/cr['path']).read_bytes());br=put('evidence/build/manifest.json',build);comp['baseline_build_ref']=br;plan['baseline_build_ref']=br
  # Existing imported helper is legitimate actual active source; mimic verify_sources import.
  helperpath='python/output_fixture_contract.py';existing=root/helperpath
  helperbefore=put(helperpath,b'fixture helper body');r=next(x for x in comp['source_files']if x['active_path']==helperpath);r['before_ref']=helperbefore;r['candidate_ref']=helperbefore
  # Contract pins and reference vectors must genuinely join, not bypass strictresolver.
  cp=next(x for x in comp['source_files']if x['active_path']=='python/calibration_epoch_auditor_contract.json');contract=json.loads((root/cp['candidate_ref']['path']).read_bytes());contract['managed_source_hashes'][helperpath]=helperbefore['sha256'];cp['candidate_ref']=put(cp['candidate_ref']['path'],contract)
  cr=put(cr['path'],comp);inv=json.loads((here/'inventory.json').read_bytes());inv['files'][0]=cr;ir=put('packet/inventory.json',inv);plan['bundle_inventory_ref']=ir
  rr=plan['genuine_source_review_ref'];review=json.loads((root/rr['path']).read_bytes());review.update(source_inventory_ref=ir,managed_source_hashes=contract['managed_source_hashes'],source_contract_ref=dict(cp['candidate_ref'],path=cp['active_path']));rr=put(rr['path'],review);plan['genuine_source_review_ref']=rr
  pr=put(plan['genuine_pointer_ref']['path'],{'review_ref':rr});plan['genuine_pointer_ref']=pr;xr=plan['independent_parser_ref'];parser=json.loads((root/xr['path']).read_bytes());parser.update(candidate_inventory_sha256=ir['sha256'],contract_sha256=cp['candidate_ref']['sha256'],review_ref=rr,pointer_ref=pr);plan['independent_parser_ref']=put(xr['path'],parser)
  plan['candidate_source_rows']=[{'expected_active_path':r['active_path'],'candidate_ref':r['candidate_ref']}for r in comp['source_files']];plan['changed_source_rows']=[{'target':r['active_path'],'before_ref':r['before_ref'],'after_ref':r['candidate_ref']}for r in comp['source_files']if r['candidate_ref']!=r['before_ref']]
  assert len(plan['changed_source_rows'])==6
  bound='evidence/qualification/worker-role-timing-platform-bound-contexts/fixture/bound-plan.json';plan['output_directory']=str(Path(bound).parent/'proof');out=root/plan['output_directory'];out.mkdir(parents=True)
  if mode=='wrong-vector':plan['changed_source_rows'].pop()
  boundref=put(bound,plan);subjects.configure_bound(bound,boundref['sha256'])
  # 24413 tiny synthetic map entries preserve exact actual main cardinality guard.
  native={f'src/fixture{i}.rs':'a'*64 for i in range(24413)};calls={'source':0,'current':0,'old':0,'equal':0,'proofpaths':0};active_helper=types.ModuleType('output_fixture_contract');active_helper.__file__=str(root/'foreign.py')if mode=='wrong-helper'else str(existing)
  def verify(root):calls['source']+=1;sys.modules['output_fixture_contract']=active_helper;return 'fixture_source'
  archive=types.ModuleType('archive');archive.verify_sources=verify
  controller=types.ModuleType('controller');controller.ARCHIVE_AUDITOR_POLICY_PATH='python/archive_auditor_binding.json';controller.build_artifact_path=lambda root,key,legacy:root/build[key]
  def current(*a,**k):calls['current']+=1;return dict(native),{}
  controller._source_map_from_freeze=current
  campaign=types.ModuleType('campaign');campaign.requires_worker_rebuild=lambda root,p:str(p.relative_to(root)).startswith('src/')
  runtime=types.ModuleType('calibration_epoch_runtime');ctx=types.SimpleNamespace(manifest={'source_freeze_ref':{},'build_manifest_ref':{'build':True}},identity={'fixture':True},read=lambda r:json.dumps(build if r.get('build')else{}).encode());runtime.load_context=lambda r:ctx
  def old(*a):calls['old']+=1;return dict(native)
  runtime.archived_source_map=old
  def equal(a,b):calls['equal']+=1;assert a==b
  runtime.require_equal_native_maps=equal
  def load(name,path):
   if name=='projected_output_fixture_contract':return types.SimpleNamespace(archived_catalog_path=lambda root,*a:root/v.CATALOG)
   if name=='projected_aux_campaign':return campaign
   if name=='proposed_granular_admission':return types.SimpleNamespace(prior_contract_dependency_paths=lambda root:{plan['historical_review_ref']['path']})
   if name=='presend_resolution':
    def paths(root):calls['proofpaths']+=1
    return types.SimpleNamespace(dependency_paths=lambda root:frozenset(),source_paths=paths)
   raise AssertionError(name)
  catalog=next(k for k in contract['managed_source_hashes']if k.startswith('python/synthetic'))
  sys.path.insert(0,str(REAL/'python'));import actions # genuine native lock, temporary root only
  modules={'archive':archive,'controller':controller,'campaign':campaign,'calibration_epoch_runtime':runtime}
  # Guard is real; no native-source checker or SDK executes at this explicit fixture boundary.
  with patch.dict(sys.modules,modules),patch.object(subjects,'HERE',here),patch.object(subjects,'COMPOSITION_SHA',cr['sha256']),patch.object(v,'ROOT',root),patch.object(v,'OUTPUT',out),patch.object(v,'free',return_value=v.MIN+1),patch.object(v,'CATALOG',catalog),patch.object(v,'CATALOG_SHA',contract['managed_source_hashes'][catalog]),patch.object(v,'load',side_effect=load):
   guard.install_guard(root,out)
   try:guard.locked_entry(root,v.main)
   except ValueError:
    if mode not in('wrong-vector','wrong-helper'):raise
    assert calls['source']==(1 if mode=='wrong-helper'else 0);return
   assert mode=='okay';result=json.loads((out/'result.json').read_bytes());assert len(result['passes'])==2 and len(result['exact_overrides'])==7;assert calls=={'source':2,'current':2,'old':2,'equal':4,'proofpaths':2};assert sys.modules['output_fixture_contract']is active_helper
class Main(unittest.TestCase):
 def test_actual_main_complete_two_passes_and_wrong_vector(self):
  for mode in('okay','wrong-vector','wrong-helper'):
   p=subprocess.run([sys.executable,'-B',str(Path(__file__).resolve()),'--child',mode],capture_output=True,text=True)
   self.assertEqual(p.returncode,0,p.stdout+p.stderr)
if __name__=='__main__':
 if '--child'in sys.argv:child(sys.argv[-1])
 else:unittest.main()
