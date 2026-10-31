"""Mocked native seams test orchestration only, never native qualification."""
import copy,hashlib,json,tempfile,unittest
from pathlib import Path
import sys
H=Path(__file__).resolve().parent;sys.path[:0]=[str(H/'candidate/python'),str(H.parents[2]/'python')]
from model_production_adapter.population_assembler import *
class Assembler(unittest.TestCase):
 def fixture(self,root,eligible=True,kind='OUTCOME'):
  def put(name,value):
   path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(canonical(value));return reference(root,path)
  ident={x:put('identity/'+x,{'synthetic':x}) for x in ('build','config','sql','data','reference')}
  request={'attempt_id':'a','cell_id':'Q1','block':'discovery','campaign_id':'test','expected_identities':{x:r['sha256'] for x,r in ident.items()}}
  request_ref=put('request.json',request);d={k:request[k] for k in ('attempt_id','cell_id','block')};d.update(record_type='DISPATCH',request_path=request_ref['path'],request_sha256=request_ref['sha256']);t={k:request[k] for k in ('attempt_id','cell_id','block')};t.update(record_type=kind,qualification={'benchmark_eligible':eligible})
  ledger=root/'ledger.jsonl';ledger.write_bytes(canonical(d)+canonical(t));ledger_ref=reference(root,ledger)
  source=put('freeze.json',{'synthetic':True});artifacts={'ledger':ledger_ref,'source_freeze':source,'mapping':put('mapping.json',{}),'protocol':put('protocol.json',{}),'admission':put('admission.json',{'status':'ADMITTED','campaign_id':'test','source_freeze_sha256':source['sha256']})}
  record={**{k:request[k] for k in ('attempt_id','cell_id','block','campaign_id')},'benchmark_eligible':eligible,'source_sha256':ledger_ref['sha256']}
  evidence=put('fullGET.json',{'synthetic_fullGET':'not native evidence'})
  inputs={'a':{'request':request_ref,'identity_artifacts':ident,'bound_evidence_refs':[evidence],'issuer_inputs':{}}}
  def export(block,path):
   path.parent.mkdir(parents=True);path.write_bytes(canonical(record));cells=path.with_suffix('.cells.json');cells.write_bytes(canonical({'source_sha256':ledger_ref['sha256'],'cells':{}}));return {'records':reference(root,path),'feasibility':reference(root,cells)}
  def issuer(record,inputs):return {'record_sha256':hashlib.sha256(canonical(record)).hexdigest(),'native_issuer':{'schema':'NATIVE_QUALIFICATION_SIDECAR_V2' if record['benchmark_eligible'] else 'EXCLUDED_NATIVE_RECORD_V2'}}
  kw=dict(block='discovery',artifacts=artifacts,catalog_sha256='catalog',campaign_id='test',target_boundary='test',repetitions=1,attempt_inputs=inputs,exporter=export,native_issuer=issuer,excluded_issuer=issuer,verify_authority=lambda m:None,sign=lambda m,key:dict(m,**{key:hashlib.sha256(canonical(m)).hexdigest()}),output='new/population.json')
  return kw,record,d,t
 def test_deterministic_output_and_complete_excluded_resolution(self):
  for eligible,kind in ((True,'OUTCOME'),(False,'OUTCOME'),(False,'RESOLUTION')):
   with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve();kw,record,d,t=self.fixture(root,eligible,kind);value=assemble(root,**kw);self.assertEqual(set(value['attempts']),{'a'});self.assertEqual((root/'new/population.json').read_bytes(),canonical(value))
    with self.assertRaisesRegex(ValueError,'EXCLUSIVE'):assemble(root,**kw)
 def test_pending_duplicate_and_missing_population_fail(self):
  for mode in ('pending','duplicate','missing'):
   with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve();kw,r,d,t=self.fixture(root);path=root/'ledger.jsonl';path.write_bytes(canonical(d)+(canonical(d)+canonical(t) if mode=='duplicate' else b'' if mode=='pending' else canonical(t)));kw['artifacts']['ledger']=reference(root,path)
    if mode=='missing':kw['attempt_inputs']={}
    with self.assertRaisesRegex(ValueError,'PENDING|DUPLICATE|EVERY_ATTEMPT'):assemble(root,**kw)
 def test_tampered_source_identity_and_fullget_bound_refs(self):
  for mode in ('source','identity','fullGET'):
   with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve();kw,r,d,t=self.fixture(root);name={'source':'freeze.json','identity':'identity/build','fullGET':'fullGET.json'}[mode];(root/name).write_text('tampered')
    with self.assertRaisesRegex(ValueError,'BOUND_REFERENCE_CHANGED'):assemble(root,**kw)
 def test_historical_native_success_relabel_refused(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();kw,r,d,t=self.fixture(root);r['benchmark_eligible']=False
   with self.assertRaisesRegex(ValueError,'HISTORICAL_SUCCESS_PROJECTION'):assemble(root,**kw)
 def test_synthetic_sidecar_cannot_be_native(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();kw,r,d,t=self.fixture(root);kw['native_issuer']=lambda *a:{'native_issuer':{'schema':'SYNTHETIC_TEST_FIXTURE_NO_NATIVE_QUALIFICATION'}}
   with self.assertRaisesRegex(ValueError,'NATIVE_SIDECAR_REQUIRED'):assemble(root,**kw)
 def test_final_native_verifier_failure_never_publishes_manifest(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();kw,r,d,t=self.fixture(root)
   def fail(m):raise ValueError('NATIVE_FULLGET_OR_IDENTITY_VALIDATOR_REJECTED')
   kw['verify_authority']=fail
   with self.assertRaisesRegex(ValueError,'NATIVE_FULLGET'):assemble(root,**kw)
   self.assertFalse((root/'new/population.json').exists())
 def test_mixed_auxiliary_population_precisely_unsupported(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();kw,r,d,t=self.fixture(root);kw['block']='auxiliary';d.update(block='auxiliary',cell_id='W01');t.update(block='auxiliary',cell_id='W01');(root/'ledger.jsonl').write_bytes(canonical(d)+canonical(t));kw['artifacts']['ledger']=reference(root,root/'ledger.jsonl')
   with self.assertRaisesRegex(ValueError,'AUXILIARY_MANIFEST_REQUIRED'):assemble(root,**kw)
if __name__=='__main__':unittest.main()
