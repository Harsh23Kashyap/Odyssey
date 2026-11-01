import contextlib,hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
H=Path(__file__).resolve().parent;R=H.parents[2]
def mod(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=mod('test_bridge_module',H/'reclaim.py');p=mod('bridge_test_core',R/'evidence/qualification/vm-three-body-lossless-candidate-v3/preserve.py');z=mod('bridge_test_ranges',R/'evidence/qualification/vm-three-body-fresh-range-recovery-candidate-v1/ranges.py')
def put(root,name,value):path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value));return p.ref(root,path)
class Bridge(unittest.TestCase):
 def fixture(self,root):
  data=b'0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHI';self.assertEqual(len(data),45);d=root/'fresh';d.mkdir();f=d/'fresh-object.tar.gz';f.write_bytes(data);archive={'path':'old.tar.gz','bytes':45,'sha256':hashlib.sha256(data).hexdigest()};identity={'ETag':'"fixed"','VersionId':None,'ContentLength':45,'LastModified':None,'Metadata':{'sha256':archive['sha256']},'ChecksumType':None,'ChecksumCRC32':None,'ChecksumCRC32C':None,'ChecksumSHA1':None,'ChecksumSHA256':None};c={'request':{'Bucket':'fake','Key':'fixed'},'archive_ref':archive,'expected_head':identity,'failed_partial_ref':{'bytes':2,'sha256':hashlib.sha256(data[:2]).hexdigest()}};rows=[]
  for i,byte in enumerate(data):
   row={'index':i,'start':i,'end':i,'bytes':1,'sha256':hashlib.sha256(bytes([byte])).hexdigest(),'etag':'"fixed"','version_id':None,'http_status':206,'content_range':f'bytes {i}-{i}/45','request_id':str(i),'completed_utc_ns':2};rows.append(row);put(root,f'fresh/range-{i:04d}-finished.json',row);put(root,f'fresh/range-{i:04d}-started.json',{'request':{**c['request'],'IfMatch':'"fixed"','Range':f'bytes={i}-{i}'},'started_utc_ns':1});put(root,f'fresh/range-{i:04d}-response.json',{'ContentLength':1,'ContentRange':row['content_range'],'ETag':'"fixed"','VersionId':None,'ResponseMetadata':{'HTTPStatusCode':206,'RequestId':str(i),'RetryAttempts':0}})
  head={**identity,'ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'head','RetryAttempts':0}}
  for n in ['head-before','head-after']:put(root,f'fresh/{n}.json',head)
  proof={'status':'FRESH_RANGE_ASSEMBLED_FULL_OBJECT_SHA_VERIFIED_NOT_SINGLE_GET','fresh_every_byte':True,'single_full_get':False,'prior_partial_reused':False,'automatic_retries':0,'request':c['request'],'head_identity':identity,'bytes':45,'sha256':archive['sha256'],'ranges':rows};receipt={'fresh_archive_ref':p.ref(root,f),'range_proof_ref':put(root,'fresh/range-proof.json',proof)};return c,receipt,{'started_utc_ns':0,'completed_utc_ns':3}
 def test_complete45ranges_whole_and_retained_prefix(self):
  with tempfile.TemporaryDirectory()as t,patch.object(z,'RANGE',1),patch.object(z,'READ',1):
   root=Path(t).resolve();c,receipt,a=self.fixture(root);m.validate_ranges(root,p,z,c,receipt,a)
 def test_missing_tampered_gap_prefix_and_headers_refuse(self):
  for attack in ['finished','request','response','prefix','gap','oldstatus']:
   with self.subTest(attack=attack),tempfile.TemporaryDirectory()as t,patch.object(z,'RANGE',1),patch.object(z,'READ',1):
    root=Path(t).resolve();c,receipt,a=self.fixture(root)
    if attack=='prefix':c['failed_partial_ref']['sha256']='0'*64
    elif attack in ['gap','oldstatus']:
     f=root/receipt['range_proof_ref']['path'];v=json.loads(f.read_bytes())
     if attack=='gap':v['ranges'].pop()
     else:v['status']='REMOTE_FULL_GET_AND_DECODE_RESTORE_PROOF_ORIGINALS_PRESERVED'
     receipt['range_proof_ref']=put(root,str(f.relative_to(root)),v)
    else:
     name={'finished':'finished','request':'started','response':'response'}[attack];f=root/f'fresh/range-0000-{name}.json';v=json.loads(f.read_bytes());v['extra']='tamper'
     if attack=='request':v['request']['IfMatch']='wrong'
     if attack=='response':v['ResponseMetadata']['HTTPStatusCode']=200
     put(root,str(f.relative_to(root)),v)
    with self.assertRaises(ValueError):m.validate_ranges(root,p,z,c,receipt,a)
 def test_source_gates_proof_decode_and_postcheck_before_unlink(self):
  source=(H/'reclaim.py').read_text();self.assertLess(source.index('validate(root,r,o,z,review_path)'),source.index('path.unlink()'));self.assertLess(source.index("p.old_verifier(root)(p.checked(root,receipt['fresh_archive_ref'])"),source.index('path.unlink()'));self.assertLess(source.index('INDEPENDENT_RESTORATION_CHECKS_REQUIRED'),source.index('path.unlink()'));self.assertIn('PARTIAL_RECLAIM_REQUIRES_MANUAL_RECONCILIATION_NOT_RETRY',source);self.assertNotIn('get_object(',source);self.assertNotIn('put_object(',source);self.assertNotIn('rmtree(',source);self.assertIn('POST_ORIGINAL_PROTECTED_SOURCE',source)
 def transaction_fixture(self,root):
  files=[];spools=[]
  for i in range(3):
   f=root/f'original-{i}';f.write_bytes(bytes([i+1]));files.append({'path':f.name,'sha256':p.digest(f),'stat':p.identity(f)})
   f=root/f'evidence/qualification/vm-three-body-preservation/s{i}';f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(bytes([i+4]));spools.append(p.ref(root,f))
  c={'plan':{'files':files,'protected_before':{},'historical_reference_refs':[],'source_freeze_sha256':'source'},'inspection':{}};review={'plan_ref':{'path':'plan.json','bytes':1,'sha256':'x'}};reviewp=root/'review.json';reviewp.write_text('{}');fakep=SimpleNamespace(**{n:getattr(p,n)for n in ['publish','ref','safe','checked','identity','digest']},rows=lambda plan:plan['files'],live=lambda root:None,WORKER_MIN=0);o=SimpleNamespace(p=fakep,tools=lambda:(lambda root:contextlib.nullcontext(),lambda root:'source'),snapshot=lambda:{},git_untracked=lambda:None,references=lambda plan,known:[]);return c,review,spools,o
 def test_tiny_transaction_exact6_and_durable_progress(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();here=root/'candidate';here.mkdir();c,review,spools,o=self.transaction_fixture(root)
   with patch.object(m,'ROOT',root),patch.object(m,'HERE',here),patch.object(m,'bootstrap',return_value=(None,o,z)),patch.object(m,'validate',return_value=(c,review,spools,[])),patch.object(m,'unopened',return_value=None):
    result=m.reclaim('review.json');self.assertEqual(result['originals_removed'],3);self.assertEqual(result['derived_spools_removed'],3);tx=root/result['transaction'];self.assertTrue((tx/'intent.json').is_file());self.assertEqual(len(list(tx.glob('*-started.json'))),6);self.assertEqual(len(list(tx.glob('*-done.json'))),6)
 def test_postsource_failure_preserves_all_spools_and_no_resume(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();here=root/'candidate';here.mkdir();c,review,spools,o=self.transaction_fixture(root);o.tools=lambda:(lambda root:contextlib.nullcontext(),lambda root:'drift')
   with patch.object(m,'ROOT',root),patch.object(m,'HERE',here),patch.object(m,'bootstrap',return_value=(None,o,z)),patch.object(m,'validate',return_value=(c,review,spools,[])),patch.object(m,'unopened',return_value=None):
    with self.assertRaisesRegex(ValueError,'POST_ORIGINAL_PROTECTED_SOURCE'):m.reclaim('review.json')
    self.assertTrue(all((root/x['path']).is_file()for x in spools));tx=next((here/'transactions').iterdir());self.assertTrue((tx/'failure.json').is_file())
    with self.assertRaisesRegex(ValueError,'UNFINISHED_RECLAIM'):m.reclaim('review.json')
 def test_actual_action_schema_roundtrip_command_tamper(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();d=root/'evidence/actions'/m.RECOVERY_ACTION;d.mkdir(parents=True);receipt={'subject_ref':{'sha256':'s'*64},'status':'synthetic-only'};rr=put(root,'fresh/recovery-receipt.json',receipt);tool='tool/recover.py';subject='subject.json';review='review.json';argv=m.UV_PREFIX+[tool,'--subject',subject,'--subject-sha256','s'*64,'--review',review,'--output','fresh'];stdout=d/'command.stdout.log';stdout.write_text(json.dumps(receipt));stderr=d/'command.stderr.log';stderr.write_bytes(b'');terminal={'schema_version':3,'action_id':m.RECOVERY_ACTION,'status':'SUCCEEDED','exit_code':0,'argv':argv,'cwd':str(root)};tr=put(root,str((d/'terminal.json').relative_to(root)),terminal);put(root,str((d/'started.json').relative_to(root)),{'action_id':m.RECOVERY_ACTION,'argv':argv});put(root,str((d/'command-started.json').relative_to(root)),{'argv':argv});put(root,str((d/'command-exit.json').relative_to(root)),{'argv':argv,'exit_code':0,'stdout_sha256':p.digest(stdout),'stderr_sha256':p.digest(stderr)})
   m.validate_action(root,p,tr,receipt,rr,tool,subject,review)
   terminal['argv']=['echo',tool]+argv[1:];tr=put(root,str((d/'terminal.json').relative_to(root)),terminal)
   with self.assertRaises(ValueError):m.validate_action(root,p,tr,receipt,rr,tool,subject,review)
 def test_metadata_leaf_symlink_refuses_without_target_read(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();outside=root/'sentinel';outside.write_bytes(b'not-json');link=root/'link.json';link.symlink_to(outside)
   with self.assertRaisesRegex(ValueError,'SYMLINK'):m.read_json(root,p,link)
if __name__=='__main__':unittest.main()
