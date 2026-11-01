import contextlib,hashlib,importlib.util,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('eight',HERE/'eight.py');e=importlib.util.module_from_spec(spec);spec.loader.exec_module(e)
class S3:
 def __init__(self,bad=False):self.objects={};self.gets=0;self.bad=bad
 def put_object(self,**k):
  assert k['IfNoneMatch']=='*';self.objects[k['Key']]=k['Body'].read();return {'ResponseMetadata':{'HTTPStatusCode':200,'RetryAttempts':0},'ChecksumSHA256':k['ChecksumSHA256']}
 def get_object(self,**k):
  self.gets+=1;b=self.objects[k['Key']];b=b[:-1] if self.bad else b
  return {'ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'g'+str(self.gets)},'ContentLength':len(b),'Body':io.BytesIO(b)}
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.r=Path(self.tmp.name).resolve();self.m=e.base(e.ROOT);self.rows=[]
  for i in range(8):
   p=self.r/f'{i}.rlib';p.write_bytes(('body'+str(i)).encode());st=self.m.metadata(p);old=dict(st,nlink=1,mode=p.stat().st_mode);row={'path':p.name,'sha256':e.digest(p),'stat':old};row['remote']=e.expected_remote(self.m,row);self.rows.append(row)
  self.doc={'source_freeze_sha256':'a'*64,'protected_refs':[],'rows':self.rows}
 def seams(self,s3):
  stack=contextlib.ExitStack();self.addCleanup(stack.close)
  for name,value in [('native_lock',lambda root:contextlib.nullcontext()),('source_authority',lambda root:'a'*64),('quiet',lambda p:None),('protected',lambda *a:(set(),set())),('clients',lambda:(s3,{'account':self.m.ACCOUNT}))]:stack.enter_context(patch.object(self.m,name,value))
  stack.enter_context(patch.object(e,'base',lambda r:self.m));stack.enter_context(patch.object(e,'validate',lambda *a:self.rows))
 def test_stat_normalization(self):
  self.assertEqual(e.expected_stat(self.rows[0]),self.m.metadata(self.r/'0.rlib'))
  self.rows[0]['stat']['nlink']=2
  with self.assertRaisesRegex(ValueError,'SINGLE_LINK'):e.expected_stat(self.rows[0])
 def test_full_eight_preserve_no_unlink(self):
  s=S3();self.seams(s);result=e.preserve(self.r,self.doc,e.TX+'/a');self.assertEqual(s.gets,8);self.assertEqual(result['files'],8);self.assertTrue(all((self.r/r['path']).exists()for r in self.rows))
 def test_bad_fullget_stops_no_success(self):
  s=S3(True);self.seams(s)
  with self.assertRaises(ValueError):e.preserve(self.r,self.doc,e.TX+'/b')
  self.assertFalse((self.r/e.TX/'b/TERMINAL.json').exists());self.assertTrue(all((self.r/r['path']).exists()for r in self.rows))
 def test_source_drift_before_sdk(self):
  s=S3();self.seams(s)
  with patch.object(self.m,'source_authority',lambda root:'b'*64),self.assertRaisesRegex(ValueError,'SOURCE_CHANGED'):e.preserve(self.r,self.doc,e.TX+'/c')
  self.assertEqual(s.gets,0)
 def test_wrong_account_before_put(self):
  s=S3();self.seams(s)
  with patch.object(self.m,'clients',lambda:(s,{'account':'foreign'})),self.assertRaisesRegex(ValueError,'WRONG_ACCOUNT'):e.preserve(self.r,self.doc,e.TX+'/d')
  self.assertFalse(s.objects)
 def test_unreviewed_reclaim_refuses(self):
  with self.assertRaisesRegex(ValueError,'DISTINCT_EXACT_ROOT'):e.proof_authority(self.r,self.m,self.doc,{}, {})
  self.assertTrue(all((self.r/r['path']).exists()for r in self.rows))
 def test_manifest_tamper_refuses(self):
  p=self.r/e.ELIGIBILITY;p.parent.mkdir(parents=True);p.write_text('{}')
  with self.assertRaisesRegex(ValueError,'ELIGIBILITY_CHANGED'):e.manifest(self.r,self.m)
 def test_base_source_pin_refuses(self):
  p=self.r/e.BASE;p.parent.mkdir(parents=True);p.write_text('raise RuntimeError()')
  with self.assertRaisesRegex(ValueError,'BASE_TOOL_CHANGED'):e.base(self.r)
 def test_fullget_hash_reject(self):
  row=self.rows[0];s=S3();s.objects[row['remote']['key']]=b'xxxxx'
  with self.assertRaisesRegex(ValueError,'REMOTE_BODY_MISMATCH'):self.m.readback(s,row['remote'])

 def test_started_symlink_refused_before_body_open(self):
  aid='1'*32;d=self.r/'evidence/actions'/aid;d.mkdir(parents=True);sentinel=self.r/'ordinary-sentinel';sentinel.write_text('DO_NOT_OPEN');(d/'started.json').symlink_to(sentinel)
  t={'schema_version':3,'action_id':aid,'status':'SUCCEEDED','exit_code':0,'operation':'engineering-command','cwd':str(self.r)};f=d/'terminal.json';f.write_text(json.dumps(t));ref=self.m.reference(self.r,f);original=Path.open
  def guarded(p,*a,**k):
   if p.resolve()==sentinel:raise AssertionError('SENTINEL_OPENED')
   return original(p,*a,**k)
  with patch.object(Path,'open',guarded),self.assertRaisesRegex(ValueError,'SYMLINK'):e.native_action(self.r,self.m,ref)
 def test_all_eligibility_header_symlinks_refused_before_open(self):
  for name in ['command-exit.json','command-started.json','command.stdout.log','command.stderr.log']:
   with self.subTest(name=name):
    d=self.r/'evidence/actions'/e.ELIGIBILITY_ACTION;d.mkdir(parents=True,exist_ok=True)
    for n in ['command-exit.json','command-started.json','command.stdout.log','command.stderr.log']:
     f=d/n
     if f.exists()or f.is_symlink():f.unlink()
     value={'argv':[],'exit_code':0,'stdout_sha256':hashlib.sha256(b'{}').hexdigest(),'stderr_sha256':hashlib.sha256(b'{}').hexdigest()} if n=='command-exit.json'else {'argv':[]} if n=='command-started.json'else {}
     f.write_text(json.dumps(value))
    # Canonical compact empty objects match the log digests above.
    sentinel=self.r/'ordinary-sentinel';sentinel.write_text('DO_NOT_OPEN');(d/name).unlink();(d/name).symlink_to(sentinel)
    p=self.r/e.ELIGIBILITY;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps({'status':'EXACT_EIGHT_DIRECT_ACTIVE_NATIVE_CLOSURE_NONOVERLAP_VERIFIED_NOT_RECLAIM_APPROVAL','selection':[{}]*8}))
    terminal=d/'terminal.json';terminal.write_text('{}');origdigest=e.digest;original=Path.open
    def guarded(path,*a,**k):
     if path.resolve()==sentinel:raise AssertionError('SENTINEL_OPENED')
     return original(path,*a,**k)
    def dig(path):return e.ELIGIBILITY_SHA if path==p else origdigest(path)
    with patch.object(Path,'open',guarded),patch.object(e,'digest',dig),patch.object(e,'native_action',lambda *a:({'argv':[]},d)),self.assertRaisesRegex(ValueError,'SYMLINK'):e.manifest(self.r,self.m)

if __name__=='__main__':unittest.main()
