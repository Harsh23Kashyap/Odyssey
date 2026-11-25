import copy,hashlib,importlib.util,json,shutil,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];CASE=ROOT/'Q/output-only-qualification-contract-v1'
sys.path.insert(0,str(ROOT/'python'))
spec=importlib.util.spec_from_file_location('qualification',ROOT/'python/qualification.py');q=importlib.util.module_from_spec(spec);sys.modules['qualification']=q;spec.loader.exec_module(q)
spec=importlib.util.spec_from_file_location('recovery',ROOT/'python/output_classifier_recovery.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class RecoveryTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
  def put(rel,data):
   p=self.root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
  self.put=put
  for name in m.PINS:put(m.CASE+'/'+name,(CASE/name).read_bytes())
  self.records=[json.loads((CASE/name).read_bytes()) for name in ['original-dispatch.jsonl','original-outcome.jsonl']]
  self.outcome=self.records[1];self.config=json.loads((ROOT/'config/campaign.json').read_bytes())
  put('config/campaign.json',(ROOT/'config/campaign.json').read_bytes())
  put('evidence/raw/auxiliary.jsonl',b''.join((CASE/name).read_bytes() for name in ['original-dispatch.jsonl','original-outcome.jsonl']))
  base='evidence/attempts/auxiliary/'+m.CELL+'/'+m.ATTEMPT
  for name in ('request.json','invoke-response.bin','artifact-index.json','trace-audit.json','application-timing-join.json'):put(base+'/'+name,(CASE/'preserved-attempt'/name).read_bytes())
  self.review={'schema_version':1,'status':'REVIEWED_SETTLED_OUTPUT_CLASSIFIER_FAILURE','decision':'ALLOW_ONLY_ORDINARY_BUDGETED_NEW_ATTEMPTS','attempt_id':m.ATTEMPT,'cell_id':m.CELL,'block':'auxiliary','campaign_id':self.config['campaign_id'],'trace_promoted':False,'budget_refunded':False,'caps_changed':False,'cell_declared_unavailable':False,'automatic_future_recovery':False}
  bindings={'config_sha256':'config/campaign.json','source_freeze_sha256':'evidence/source/freeze.json','build_manifest_sha256':'evidence/build/manifest.json','controller_sha256':'python/controller.py','qualification_sha256':'python/qualification.py','recovery_sha256':'python/output_classifier_recovery.py'}
  for field,rel in bindings.items():
   if rel!='config/campaign.json':put(rel,b'offline test binding '+rel.encode())
   self.review[field]=hashlib.sha256((self.root/rel).read_bytes()).hexdigest()
  self.review['independent_reviews']=[]
  for model in ['sol','terra']:
   rel='reviews/'+model+'.txt';raw=('offline review fixture '+model).encode();put(rel,raw)
   self.review['independent_reviews'].append({'model':'gpt-5.6-'+model,'path':rel,'sha256':hashlib.sha256(raw).hexdigest(),'disposition':'FINDINGS_RECONCILED'})
  auth={'schema_version':1,'attempt_id':m.ATTEMPT,'decision':'REVIEWED_EXACT_CLASSIFIER_RECOVERY','source_bindings':{key:self.review[key] for key in ('config_sha256','controller_sha256','qualification_sha256','recovery_sha256')},'independent_reviews':self.review['independent_reviews']}
  authraw=json.dumps(auth).encode();authsha=hashlib.sha256(authraw).hexdigest();authrel='python/output_classifier_recovery_review.json';put(authrel,authraw);put('evidence/source/objects/'+authsha,authraw)
  freeze={'artifacts':[{'path':authrel,'sha256':authsha,'archived_path':'evidence/source/objects/'+authsha}]};put('evidence/source/freeze.json',json.dumps(freeze).encode());self.review['source_freeze_sha256']=hashlib.sha256((self.root/'evidence/source/freeze.json').read_bytes()).hexdigest()
  self.save()
 def tearDown(self):self.tmp.cleanup()
 def save(self):self.put(m.REVIEW,json.dumps(self.review).encode())
 def valid(self,outcome=None,records=None):return m.reviewed_classifier_failure(self.root,self.config,'auxiliary',outcome if outcome is not None else self.outcome,records if records is not None else self.records)
 def test_exact_review_accepts_without_mutating_ledger(self):
  before=(self.root/'evidence/raw/auxiliary.jsonl').read_bytes();self.assertTrue(self.valid());self.assertEqual(before,(self.root/'evidence/raw/auxiliary.jsonl').read_bytes());self.assertFalse(self.outcome['qualification']['benchmark_eligible'])
 def test_absent_review_cannot_resume(self):
  (self.root/m.REVIEW).unlink();self.assertFalse(self.valid())
 def test_other_attempt_and_block_not_covered(self):
  o=copy.deepcopy(self.outcome);o['attempt_id']='future-failure';self.assertFalse(self.valid(outcome=o));self.assertFalse(m.reviewed_classifier_failure(self.root,self.config,'overhead',self.outcome,self.records))
 def test_review_cannot_refund_or_promote(self):
  for name in ['trace_promoted','budget_refunded','caps_changed','cell_declared_unavailable','automatic_future_recovery']:
   self.review[name]=True;self.save()
   with self.assertRaises(ValueError):self.valid()
   self.review[name]=False
 def test_changed_source_invalidates_review(self):
  self.put('python/controller.py',b'changed')
  with self.assertRaises(ValueError):self.valid()
 def test_duplicate_or_changed_pair_rejected(self):
  with self.assertRaises(ValueError):self.valid(records=self.records+[self.outcome])
  changed=copy.deepcopy(self.outcome);changed['qualification']['benchmark_eligible']=True
  with self.assertRaises(ValueError):self.valid(outcome=changed)
 def test_preserved_evidence_tamper_rejected(self):
  self.put(m.CASE+'/preserved-attempt/request.json',b'{}')
  with self.assertRaises(ValueError):self.valid()
 def test_same_attempt_extra_ledger_record_rejected(self):
  p=self.root/'evidence/raw/auxiliary.jsonl';p.write_bytes(p.read_bytes()+json.dumps(self.outcome).encode()+b'\n')
  with self.assertRaises(ValueError):self.valid()
 def test_unfrozen_authorization_rejected(self):
  self.put('python/output_classifier_recovery_review.json',b'{}')
  with self.assertRaises(ValueError):self.valid()
 def test_symlink_ledger_rejected(self):
  p=self.root/'evidence/raw/auxiliary.jsonl';raw=p.read_bytes();p.unlink();other=self.root/'other-ledger';other.write_bytes(raw);p.symlink_to(other)
  with self.assertRaises(ValueError):self.valid()
if __name__=='__main__':unittest.main(verbosity=2)
