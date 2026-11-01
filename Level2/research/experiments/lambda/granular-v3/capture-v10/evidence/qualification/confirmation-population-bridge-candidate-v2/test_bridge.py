import copy,hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
s=importlib.util.spec_from_file_location('bridge',Path(__file__).with_name('bridge.py'));b=importlib.util.module_from_spec(s);s.loader.exec_module(b)
class FixtureBackend:
 mode='SYNTHETIC_ONLY';catalog_sha='fixture-catalog'
 def validate_model(self,m):b.need(m.get('schema_version')==4 and m.get('valid_fixture_model')is True,'INVALID_FROZEN_MODEL')
 def replay(self,m,p):b.need(p.get('fixture_replay_valid')is True,'INVALID_PREDICTION')
 def record_digest(self,r):return b.sha(b.encoded(r))
 def issue(self,r,inputs):return {'record_sha256':self.record_digest(r),'fixture_only':True}
class Tests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.r=Path(self.t.name).resolve();self.backend=FixtureBackend();self.spec=self.fixture()
 def put(self,path,value,lines=False):
  p=self.r/path;p.parent.mkdir(parents=True,exist_ok=True);raw=b''.join(b.encoded(x)for x in value)if lines else b.encoded(value);p.write_bytes(raw);return {'path':path,'bytes':len(raw),'sha256':b.sha(raw)}
 def fixture(self):
  model=self.put('evidence/qualification/model.json',{'schema_version':4,'campaign_id':'fixture','model_sha256':'frozen','valid_fixture_model':True});freeze=self.put('evidence/qualification/freeze.json',{})
  artifacts={k:self.put('evidence/qualification/'+k+'.json',{})for k in ('mapping','protocol','feasibility')};artifacts.update(source_freeze=freeze,admission=self.put('evidence/qualification/admission.json',{'status':'ADMITTED','block':'confirmation_current','campaign_id':'fixture','model_sha256':'frozen','source_freeze_sha256':freeze['sha256']}))
  records=[];ledger=[];inputs={}
  for i,eligible in enumerate((True,False)):
   record={'campaign_id':'fixture','block':'confirmation','cell_id':'cell','attempt_id':str(i),'benchmark_eligible':eligible};records.append(record);request=self.put('evidence/attempts/confirmation/'+str(i)+'/request.json',record);prediction=self.put('evidence/attempts/confirmation/'+str(i)+'/prediction.json',dict(record,model_sha256='frozen',request_sha256=request['sha256'],issued_utc_ns=10,fixture_replay_valid=True));ledger.extend([dict(record,record_type='DISPATCH',request_path=request['path'],request_sha256=request['sha256'],dispatch_started_utc_ns=20),dict(record,record_type='OUTCOME')]);inputs[str(i)]={'request':request,'prediction':prediction,'archive_index':None,'identity_artifacts':{},'issuer_inputs':{}}
  artifacts['ledger']=self.put('evidence/raw/confirmation.jsonl',ledger,True);artifacts['records']=self.put('evidence/qualification/records.jsonl',records,True)
  return {'schema':'CONFIRMATION_CLOSURE_SPEC_V1','block':'confirmation_current','evidence_mode':'SYNTHETIC_ONLY','campaign_id':'fixture','model':model,'artifacts':artifacts,'attempt_inputs':inputs,'repetitions':10,'target_boundary':'fixture','report_path':'evidence/reports/confirmation.json'}
 def run_spec(self):return b.assemble(self.r,self.spec,self.backend)
 def test_positive_complete_including_excluded(self):
  v=self.run_spec();self.assertEqual(set(v['sidecars']),{'0','1'});self.assertEqual(len(v['prediction_refs']),2);self.assertFalse(v['native_admission_issued']);self.assertEqual(v['manifest']['evidence_mode'],'SYNTHETIC_ONLY')
 def change_prediction(self,**fields):
  x=self.spec['attempt_inputs']['0'];p=json.loads((self.r/x['prediction']['path']).read_bytes());p.update(fields);x['prediction']=self.put(x['prediction']['path'],p)
 def test_invalid_model(self):
  self.spec['model']=self.put('evidence/qualification/model2.json',{'schema_version':4,'valid_fixture_model':False})
  with self.assertRaisesRegex(ValueError,'INVALID_FROZEN'):self.run_spec()
 def test_prediction_after_or_equal_dispatch(self):
  for issued in (20,21):
   self.change_prediction(issued_utc_ns=issued)
   with self.assertRaisesRegex(ValueError,'BEFORE_DISPATCH'):self.run_spec()
 def test_prediction_foreign_model_or_invalid_replay(self):
  self.change_prediction(model_sha256='foreign')
  with self.assertRaisesRegex(ValueError,'PREDICTION_SUBJECT'):self.run_spec()
  self.change_prediction(model_sha256='frozen',fixture_replay_valid=False)
  with self.assertRaisesRegex(ValueError,'INVALID_PREDICTION'):self.run_spec()
 def test_missing_pending_duplicate_attempts(self):
  ref=self.spec['artifacts']['ledger'];rows=b.parse_rows((self.r/ref['path']).read_bytes())
  for changed in (rows[:-1],rows+[rows[0]]):
   self.spec['artifacts']['ledger']=self.put(ref['path'],changed,True)
   with self.assertRaisesRegex(ValueError,'SETTLED|DUPLICATE'):self.run_spec()
 def test_wrongblock_and_synthetic_native_mismatch(self):
  self.spec['block']='discovery'
  with self.assertRaisesRegex(ValueError,'CURRENT_ONLY'):self.run_spec()
  self.spec['block']='confirmation_current';self.spec['evidence_mode']='NATIVE_CAPTURE'
  with self.assertRaisesRegex(ValueError,'EVIDENCE_MODE'):self.run_spec()
 def test_reserve_escape_symlink_denied_before_read(self):
  for path in ('evidence/raw/reserve.jsonl','../other','evidence/sealed-reserve/x','evidence/attempts/confirmation_current/x'):
   with self.subTest(path=path),self.assertRaises(ValueError):b.Reader(self.r).path(path)
  target=self.r/'ordinary';target.write_bytes(b'sentinel');link=self.r/'link';link.symlink_to(target)
  with self.assertRaisesRegex(ValueError,'SYMLINK'):b.Reader(self.r).read({'path':'link','bytes':8,'sha256':b.sha(b'sentinel')})
 def test_missing_admission_and_export_population(self):
  self.spec['artifacts']['admission']=self.put('evidence/qualification/noadmit.json',{'status':'QUALIFIED'})
  with self.assertRaisesRegex(ValueError,'ADMISSION_REQUIRED'):self.run_spec()
 def test_identity_mutation_and_missing_input(self):
  (self.r/self.spec['model']['path']).write_bytes(b'{}')
  with self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):self.run_spec()
 def test_native_issuer_rejects_reserve_ledger_before_delegate(self):
  native=b.NativeBackend.__new__(b.NativeBackend);native.root=self.r
  inputs={'ledger_relative':'evidence/raw/reserve.jsonl','attempt_id':'0','block':'confirmation','source_freeze_ref':{},'job_ref':{},'result_ref':{},'terminal_ref':{}}
  with self.assertRaisesRegex(ValueError,'NATIVE_CONFIRMATION_LEDGER'):native.issue({'attempt_id':'0','benchmark_eligible':True},inputs)
  inputs={'ledger_ref':{'path':'evidence/raw/reserve.jsonl'},'attempt_id':'0','source_freeze_ref':{},'evidence_refs':{}}
  with self.assertRaisesRegex(ValueError,'EXCLUDED_CONFIRMATION_LEDGER'):native.issue({'attempt_id':'0','benchmark_eligible':False},inputs)
 def test_arbitrary_sealed_components_and_ref_cap(self):
  from unittest.mock import patch
  for p in ('evidence/sealed-store/x','evidence/attempts/confirmation/sealed-diagnostic/x'):
   with self.subTest(p=p),self.assertRaises(ValueError):b.Reader(self.r).path(p)
  (self.r/'large').write_bytes(b'012345678')
  with patch.object(b,'CAP',8),self.assertRaisesRegex(ValueError,'BOUND'):b.Reader(self.r).ref('large')
if __name__=='__main__':unittest.main()
