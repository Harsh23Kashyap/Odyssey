import contextlib,copy,hashlib,importlib.util,io,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('additional',HERE/'additional.py');a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
class S3:
 def __init__(self):self.objects={}
 def put_object(self,**k):
  assert k['IfNoneMatch']=='*'and k['ContentType']=='application/gzip'and 'ContentEncoding'not in k;b=b''
  while c:=k['Body'].read():b+=c
  assert len(b)==k['ContentLength'];self.objects[k['Key']]=b;return {'ResponseMetadata':{'HTTPStatusCode':200,'RetryAttempts':0,'RequestId':'put'},'ChecksumSHA256':k['ChecksumSHA256']}
 def get_object(self,**k):
  b=self.objects[k['Key']];return {'Body':io.BytesIO(b),'ContentLength':len(b),'ResponseMetadata':{'HTTPStatusCode':200,'RetryAttempts':0,'RequestId':'get'}}
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.r=Path(self.tmp.name).resolve();self.m,self.g=a.deps(a.ROOT);self.original_digest=a.digest
 def fixture(self):
  selected=[]
  for i in range(147):
   p=self.r/a.PREFIX/f'deps/libtiny{i}.rlib';p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(('body'+str(i)).encode());st=self.m.metadata(p);selected.append({'path':str(p.relative_to(self.r)),'sha256':a.digest(p),'stat':dict(st,nlink=1,mode=p.lstat().st_mode)})
  v={'selection':selected,'source_freeze_checks':[{'ref':{'sha256':'fixture'}}]};return v,a.rows_from_manifest(v)
 def prior_seam(self):
  p=self.r/a.PRIOR8;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('{"selection":[]}');return patch.object(a,'digest',lambda path:a.PRIOR8_SHA if path==p else self.original_digest(path))
 def test_mode_nlink_conversion_and_invalid_nlink(self):
  v,rows=self.fixture();self.assertEqual(rows[0]['stat'],self.m.metadata(self.r/rows[0]['path']));v['selection'][0]['stat']['nlink']=2
  with self.assertRaisesRegex(ValueError,'SINGLE_LINK'):a.rows_from_manifest(v)
 def test_manifest_tamper_refuses_before_provenance(self):
  p=self.r/a.MANIFEST;p.parent.mkdir(parents=True);p.write_text('{}')
  with self.assertRaisesRegex(ValueError,'MANIFEST_PIN'):a.eligibility(self.r,self.m)
 def test_exact_count_payload_stat_and_prior_probe_scope(self):
  v,rows=self.fixture()
  with self.prior_seam():
   observations=a.validate_rows(self.r,self.m,self.g,v,rows,True);self.assertEqual(len(observations),147)
   with self.assertRaisesRegex(ValueError,'EXACT147'):a.validate_rows(self.r,self.m,self.g,v,rows[:-1],True)
   r=copy.deepcopy(rows);r[0]['stat']['mtime_ns']+=1
   with self.assertRaisesRegex(ValueError,'IDENTITY'):a.validate_rows(self.r,self.m,self.g,v,r,True)
   r=copy.deepcopy(rows);r[0]['sha256']='0'*64
   with self.assertRaisesRegex(ValueError,'BODY_CHANGED'):a.validate_rows(self.r,self.m,self.g,v,r,True)
   r=copy.deepcopy(rows);r[0]['path']=str(Path(a.PREFIX)/'deps/libsqlparser-2db30e10802f9fb4.rlib')
   with self.assertRaisesRegex(ValueError,'COMPILER_SCOPE'):a.validate_rows(self.r,self.m,self.g,v,r,False)
 def test_allocation_gauge_drift_allowed_no_other_field(self):
  v,rows=self.fixture();rows[0]['stat']['allocated_bytes']+=4096
  with self.prior_seam():self.assertEqual(len(a.validate_rows(self.r,self.m,self.g,v,rows,True)),147)
  for k,val in rows[0]['stat'].items():
   if k=='allocated_bytes':continue
   self.assertFalse(self.g.identity_equal(dict(rows[0]['stat'],**{k:val+1}),rows[0]['stat']))
 def test_changed_source_context_ref_refuses(self):
  v={'source_freeze_checks':[{'ref':{'path':'missing','bytes':1,'sha256':'0'*64},'artifact_count':0}]*3,'build_refs':[{}]*3}
  with self.assertRaises(FileNotFoundError):a.validate_context(self.r,self.m,v,[])
 def test_protected_inode_overlap_refuses(self):
  v,rows=self.fixture();v.update(source_freeze_checks=[{'ref':{'fixture':'f'},'artifact_count':0}]*3,build_refs=[{'fixture':'b'}]*3,protected_review_ref={'fixture':'p'})
  def data(root,m,ref):return {'artifacts':[]} if ref.get('fixture')=='f'else {'protected_refs':[{'sha256':'safe'}]*111}
  with patch.object(a,'checked',data),patch.object(self.m,'checked',return_value=b'{}'),patch.object(self.m,'protected',return_value=(set(),{(rows[0]['stat']['dev'],rows[0]['stat']['inode'])})),self.assertRaisesRegex(ValueError,'PROTECTED_PATH_INODE'):a.validate_context(self.r,self.m,v,rows)
 def test_missing_root_review_cannot_unlink(self):
  with self.assertRaisesRegex(ValueError,'DISTINCT_ROOT'):a.validate_proof(self.r,self.m,self.g,{}, {}, {})
 def test_real_action_fake_s3_full147_consumer_and_tamper(self):
  # Actual native action/temp kernel flock + codec/GET consumer. Source authority,
  # eligibility and protected-context/liveness are EXPLICIT fixture seams.
  v,rows=self.fixture();s3=S3();tool=self.r/'evidence/qualification/fixture/additional.py';tool.parent.mkdir(parents=True);tool.write_bytes((HERE/'additional.py').read_bytes());plan=self.r/'outer.json';doc={'fixture':'not-real-manifest'};plan.write_text(json.dumps(doc));pr=self.m.reference(self.r,plan);txname=a.TX+'/positive';sys.path.insert(0,str(a.ROOT/'python'));from actions import run_action
  with contextlib.ExitStack()as st:
   st.enter_context(patch.object(a,'__file__',str(tool)));st.enter_context(patch.object(a,'deps',return_value=(self.m,self.g)));st.enter_context(patch.object(a,'validate',return_value=(v,rows,[],[])));st.enter_context(patch.object(a,'validate_context',return_value=[]));st.enter_context(patch.object(a,'outer',return_value=doc));st.enter_context(patch.object(a,'eligibility',return_value=v))
   for name,fn in [('source_authority',lambda *x:'fixture'),('quiet',lambda *x:None),('protected',lambda *x:(set(),set())),('clients',lambda:(s3,{'account':self.m.ACCOUNT}))]:st.enter_context(patch.object(self.m,name,fn))
   def callback(d):return {'status':a.preserve(self.r,doc,txname),'artifact_paths':list((self.r/txname).glob('*.json'))}
   action=run_action(self.r,'engineering-command',a.argv(self.r,pr,txname,sys.executable),callback,inputs=[tool,plan]);pref=self.m.reference(self.r,self.r/txname/'TERMINAL.json');review={'status':'ROOT_APPROVED_ADDITIONAL_147_GZIP_PRESERVED_RECLAIM','tool_ref':self.m.reference(self.r,tool),'outer_plan_sha256':self.m.sha(a.encode(doc)),'preservation_terminal_ref':pref,'plan_ref':pr,'preservation_action_terminal_ref':self.m.reference(self.r,self.r/f'evidence/actions/{action["action_id"]}/terminal.json')};checked_v,checked_rows=a.validate_proof(self.r,self.m,self.g,doc,pref,review);self.assertEqual(len(checked_rows),147)
   done=self.r/txname/'100.DONE.json';data=json.loads(done.read_bytes());data['verified_original_sha256']='0'*64;done.write_text(json.dumps(data))
   with self.assertRaisesRegex(ValueError,'GENUINE_PERFILE'):a.validate_proof(self.r,self.m,self.g,doc,pref,review)
  self.assertEqual(len(s3.objects),147);self.assertTrue(all((self.r/r['path']).exists()for r in rows));self.assertFalse(list((self.r/txname).glob('*.gz')))

 def test_real_relative_producer_vector_and_absolute_identity(self):
  rel='evidence/qualification/historical-additional-intermediate-eligibility-v1/prepare.py';p=self.r/rel;p.parent.mkdir(parents=True);p.write_text('fixture-source');ref=self.m.reference(self.r,p)
  for argv in [['python3','-B',rel],['python3','-B',str(p)]]:
   with self.subTest(argv=argv):self.assertTrue(a.producer_script_matches(self.r,self.m,{'cwd':str(self.r),'argv':argv},ref))
 def test_producer_script_wrongcwd_escape_path_symlink_hash_refused(self):
  p=self.r/'public/prepare.py';p.parent.mkdir();p.write_text('fixture');ref=self.m.reference(self.r,p)
  with self.assertRaisesRegex(ValueError,'CWD'):a.producer_script_matches(self.r,self.m,{'cwd':str(self.r/'foreign'),'argv':['python3',str(p)]},ref)
  with self.assertRaisesRegex(ValueError,'ESCAPE'):a.producer_script_matches(self.r,self.m,{'cwd':str(self.r),'argv':['python3','/foreign/prepare.py']},ref)
  for rel in ['public/../public/prepare.py','../prepare.py']:
   with self.subTest(rel=rel),self.assertRaises(ValueError):a.producer_script_matches(self.r,self.m,{'cwd':str(self.r),'argv':['python3',rel]},ref)
  other=self.r/'public/other.py';other.write_text('fixture');self.assertFalse(a.producer_script_matches(self.r,self.m,{'cwd':str(self.r),'argv':['python3',str(other)]},ref))
  link=self.r/'public/link.py';link.symlink_to(p)
  with self.assertRaisesRegex(ValueError,'SYMLINK'):a.producer_script_matches(self.r,self.m,{'cwd':str(self.r),'argv':['python3',str(link)]},ref)
  p.write_text('tampered')
  with self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):a.producer_script_matches(self.r,self.m,{'cwd':str(self.r),'argv':['python3',str(p)]},ref)

if __name__=='__main__':unittest.main()
