import copy,importlib.util,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
s=importlib.util.spec_from_file_location('recover',Path(__file__).with_name('recover.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Client:
 def __init__(self,body,version=None):self.body=body;self.version=version;self.calls=[]
 def get_object(self,**kw):self.calls.append(kw);return {'Body':io.BytesIO(self.body),'VersionId':self.version,'ContentLength':len(self.body),'ResponseMetadata':{'HTTPStatusCode':200,'RetryAttempts':0,'RequestId':'fixture'}}
class Tests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.r=Path(self.t.name).resolve();self.body=b'original-json-bytes\n';self.row={'bucket':'bucket','key':'campaign/prefix/auditor/jobs/job-00000000.json','version_id':None,'sha256':m.sha(self.body),'bytes':len(self.body),'role':'job','attempt_id':'fixture','reason':'ORIGINAL_LOCAL_BODY_MISSING'};aws={'account':'356764711652','region':'us-west-1','profile':'edinburgh-shyam','bucket':'bucket','artifact_prefix':'campaign/prefix'};c=self.put('config/campaign.json',{'campaign_id':'fixture','aws':aws});inv=self.put('evidence/qualification/objects.json',{'objects':[dict({k:v for k,v in self.row.items()if k in ('bucket','key','version_id','sha256','bytes')},local_ref={'path':'evidence/qualification/missing','bytes':len(self.body),'sha256':m.sha(self.body)})]});rec=self.put('evidence/qualification/recovery.json',{'recovery_objects':[self.row]});self.plan={'schema':'ORIGINAL_MODEL_PROOF_RECOVERY_PLAN_V1','campaign_id':'fixture','config_ref':c,'inventory_ref':inv,'recovery_ref':rec,'source_refs':[c,self.put('evidence/source/freeze.json',{}),self.put('evidence/build/manifest.json',{})],'output':'evidence/qualification/model-original-proof-recovery/fixture','max_total_bytes':m.MAX_TOTAL,'minimum_free_bytes':m.RESERVE}
 def put(self,path,obj):
  p=self.r/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(m.encoded(obj));return m.ref(self.r,p)
 def test_full_body_success_no_overwrite(self):
  c=Client(self.body);proof=m.transfer(c,self.row,self.r/'new.partial',m.RESERVE);self.assertEqual(proof['sha256'],self.row['sha256']);self.assertEqual(c.calls[0]['ExpectedBucketOwner'],'356764711652');self.assertNotIn('VersionId',c.calls[0])
  with self.assertRaises(FileExistsError):m.transfer(c,self.row,self.r/'new.partial',m.RESERVE)
 def test_corruption_and_partial_keep_bytes(self):
  for name,raw in [('corrupt',b'x'*len(self.body)),('partial',self.body[:-1])]:
   with self.subTest(name=name),self.assertRaises(ValueError):m.transfer(Client(raw),self.row,self.r/name,m.RESERVE)
   if(self.r/name).exists():self.assertEqual((self.r/name).read_bytes(),raw)
 def test_unknown_or_mismatched_version(self):
  with self.assertRaisesRegex(ValueError,'VERSION'):m.transfer(Client(self.body,'unexpected'),self.row,self.r/'x',m.RESERVE)
  row=dict(self.row,version_id='original-version');p=m.transfer(Client(self.body,'original-version'),row,self.r/'v',m.RESERVE);self.assertEqual(p['version_id'],'original-version')
 def test_plan_scope_ambiguity_and_source_conflict(self):
  m.resolve(self.r,self.plan);bad=copy.deepcopy(self.plan);bad['source_refs'][1]['sha256']='0'*64
  with self.assertRaisesRegex(ValueError,'REF_CHANGED'):m.resolve(self.r,bad)
  recovery=dict(self.row,role='trace');self.plan['recovery_ref']=self.put('evidence/qualification/recovery2.json',{'recovery_objects':[recovery]})
  with self.assertRaisesRegex(ValueError,'ROLE_REASON'):m.resolve(self.r,self.plan)
 def test_duplicate_inventory_identity_conflict(self):
  doc=json.loads(m.read(self.r,self.plan['inventory_ref']));doc['objects'].append(dict(doc['objects'][0],bytes=999));self.plan['inventory_ref']=self.put('evidence/qualification/badinv.json',doc)
  with self.assertRaisesRegex(ValueError,'AMBIGUOUS'):m.resolve(self.r,self.plan)
 def test_reserve_symlink_escape(self):
  for path in ('evidence/sealed-reserve/x','evidence/raw/reserve.jsonl','../x'):
   with self.assertRaises(ValueError):m.safe(self.r,path)
  link=self.r/'link';link.symlink_to(self.r/'config/campaign.json')
  with self.assertRaisesRegex(ValueError,'SYMLINK'):m.safe(self.r,'link')
 def test_capacity_and_failed_transaction_preserved(self):
  with patch.object(m,'free',return_value=m.RESERVE):
   with self.assertRaisesRegex(ValueError,'INITIAL_HEADROOM'):m.recover_locked(self.r,self.plan,Client(self.body),{'Account':'356764711652'})
  with self.assertRaises(ValueError):m.recover_locked(self.r,self.plan,Client(b'x'*len(self.body)),{'Account':'356764711652'})
  out=self.r/self.plan['output'];self.assertTrue((out/'FAILED.json').exists());self.assertTrue((out/'0.partial').exists());self.assertFalse((out/'TERMINAL.json').exists())
 def test_fake_s3_full_transaction_source_bodies_unchanged(self):
  proofs=m.recover_locked(self.r,self.plan,Client(self.body),{'Account':'356764711652'});self.assertEqual(len(proofs),1);self.assertEqual((self.r/proofs[0]['local_ref']['path']).read_bytes(),self.body);self.assertTrue((self.r/self.plan['output']/'TERMINAL.json').exists())
 def test_real_cli_inspect_and_source_refusal_no_sdk(self):
  import subprocess,sys
  pr=self.put('evidence/qualification/plan.json',self.plan);cmd=[sys.executable,'-B',str(Path(m.__file__).resolve()),'--root',str(self.r),'--plan-ref',json.dumps(pr)];v=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(v.returncode,0,v.stderr);self.assertEqual(json.loads(v.stdout)['status'],'READ_ONLY_PLAN_BOUND_NOT_RECOVERED');(self.r/'evidence/build/manifest.json').write_bytes(b'changed');v=subprocess.run(cmd,capture_output=True,text=True);self.assertNotEqual(v.returncode,0);self.assertIn('REF_CHANGED',v.stderr)
 def test_updated_inventory_resolves_recovered_body_and_preserves_unselected(self):
  old=json.loads(m.read(self.r,self.plan['inventory_ref']));unselected=dict(old['objects'][0],key='campaign/prefix/unselected',local_ref={'path':'evidence/qualification/still-missing','sha256':self.row['sha256'],'bytes':self.row['bytes']});old['objects'].append(unselected);self.plan['inventory_ref']=self.put('evidence/qualification/inventory-with-unselected.json',old)
  proofs=m.recover_locked(self.r,self.plan,Client(self.body),{'Account':'356764711652'});out=self.r/self.plan['output'];terminal=json.loads((out/'TERMINAL.json').read_bytes());updated=json.loads(m.read(self.r,terminal['updated_inventory_ref']));self.assertEqual(updated['objects'][1],unselected);self.assertEqual(updated['objects'][0]['local_ref'],proofs[0]['local_ref']);self.assertFalse((self.r/old['objects'][0]['local_ref']['path']).exists())
  import sys
  folder=Path(__file__).parent.parent/'confirmation-admission-issuer-candidate-v2';spec=importlib.util.spec_from_file_location('fixture_confirmation_issuer',folder/'issuer.py');issuer=importlib.util.module_from_spec(spec);spec.loader.exec_module(issuer)
  with patch.dict(sys.modules,{'issuer':issuer}):
   spec=importlib.util.spec_from_file_location('fixture_confirmation_automatic',folder/'automatic.py');automatic=importlib.util.module_from_spec(spec);spec.loader.exec_module(automatic)
  objects=automatic.Objects(issuer.Reader(self.r),updated);resolved,missing=objects.resolve(self.row['bucket'],self.row['key'],self.row,'fixture','job');self.assertIsNone(missing);self.assertEqual((self.r/resolved['path']).read_bytes(),self.body)
 def test_incomplete_or_wrong_subject_cannot_publish_revised_inventory(self):
  with self.assertRaisesRegex(ValueError,'COMPLETE_RECOVERY'):m.revised_inventory(self.r,self.plan,[])
  proofs=m.recover_locked(self.r,self.plan,Client(self.body),{'Account':'356764711652'});bad=copy.deepcopy(proofs);bad[0]['attempt_id']='foreign'
  with self.assertRaisesRegex(ValueError,'RECOVERED_REQUEST'):m.revised_inventory(self.r,self.plan,bad)
if __name__=='__main__':unittest.main()
