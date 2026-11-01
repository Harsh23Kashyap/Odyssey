import contextlib,hashlib,importlib.util,io,json,sys,tempfile,unittest,zlib
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('gzip_cache',HERE/'gzip_cache.py');g=importlib.util.module_from_spec(s);s.loader.exec_module(g)
class S3:
 def __init__(self,bodies=None):self.objects=bodies or {};self.puts=[];self.gets=[]
 def put_object(self,**k):
  assert k['IfNoneMatch']=='*' and k['ContentType']=='application/gzip' and 'ContentEncoding'not in k
  b=b''
  while c:=k['Body'].read():b+=c
  assert len(b)==k['ContentLength'];self.objects[k['Key']]=b;self.puts.append(k['Key']);return {'ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'put','RetryAttempts':0},'ChecksumSHA256':k['ChecksumSHA256']}
 def get_object(self,**k):
  self.gets.append(k['Key']);b=self.objects[k['Key']];return {'Body':io.BytesIO(b),'ContentLength':len(b),'ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'get','RetryAttempts':0}}
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.r=Path(self.tmp.name).resolve();self.m=g.load_base(g.ROOT);self.p=self.r/'tiny.rlib';self.raw=b'compiler-body'*1000;self.p.write_bytes(self.raw);self.row={'path':self.p.name,'bytes':len(self.raw),'sha256':g.digest(self.p),'stat':self.m.metadata(self.p)};c=zlib.compressobj(1,zlib.DEFLATED,31);self.gz=c.compress(self.raw)+c.flush()
 def get(self,b,row=None):
  remote={'bucket':self.m.BUCKET,'key':'fixture','bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()};return g.decoded_get(S3({'fixture':b}),self.m,remote,row or self.row)
 def test_good_fullget(self):self.assertTrue(self.get(self.gz)['single_member_eof_crc_valid'])
 def test_raw_not_gzip(self):
  with self.assertRaises(zlib.error):self.get(self.raw)
 def test_corrupt_crc(self):
  with self.assertRaises(zlib.error):self.get(self.gz[:-5]+bytes([self.gz[-5]^1])+self.gz[-4:])
 def test_truncation(self):
  with self.assertRaisesRegex(ValueError,'EOF'):self.get(self.gz[:-1])
 def test_decoded_overrun(self):
  with self.assertRaisesRegex(ValueError,'OVERRUN'):self.get(self.gz,dict(self.row,bytes=3))
 def test_trailing_and_concat(self):
  for b in [self.gz+b'trailing',self.gz+self.gz]:
   with self.subTest(length=len(b)),self.assertRaisesRegex(ValueError,'TRAILING'):self.get(b)
 def test_encoded_hash_mismatch(self):
  remote={'bucket':self.m.BUCKET,'key':'x','bytes':len(self.gz),'sha256':'0'*64}
  with self.assertRaisesRegex(ValueError,'ENCODED_GET_SHA'):g.decoded_get(S3({'x':self.gz}),self.m,remote,self.row)
 def test_encode_metadata_and_roundtrip(self):
  out=self.r/'spool.gz';v=g.compress_one(self.r,self.m,self.row,out);self.assertEqual(v['original_sha256'],self.row['sha256']);self.assertEqual(out.read_bytes(),self.gz)
  self.p.write_bytes(b'changed')
  with self.assertRaisesRegex(ValueError,'STAT_BEFORE'):g.compress_one(self.r,self.m,self.row,self.r/'next.gz')
 def test_missing_review_no_original_unlink(self):
  with self.assertRaisesRegex(ValueError,'DISTINCT_ROOT'):g.validate_proof(self.r,self.m,{}, {}, {})
  self.assertEqual(self.p.read_bytes(),self.raw)
 def test_source_pin_refusal(self):
  p=self.r/g.SOURCE_PLAN;p.parent.mkdir(parents=True);p.write_text('{}')
  with self.assertRaisesRegex(ValueError,'SOURCE_PLAN_PIN'):g.outer(self.r,self.m)
 def test_positive_native_action_fake_s3(self):
  # Genuine native action/temporary flock; native source/selection/protected/liveness
  # are explicit fixture seams, NOT actual campaign qualification.
  sys.path.insert(0,str(g.ROOT/'python'));from actions import run_action
  source={'rows':[self.row],'source_freeze_sha256':'fixture','protected_refs':[],'ack_relative':'evidence/control/stop-resumed.json'};doc={'fixture':'synthetic-one-row-not-actual1643'};s3=S3();outname=g.TX+'/fixture';tool=HERE/'gzip_cache.py';plan=self.r/'outer.json';plan.write_text(json.dumps(doc))
  with contextlib.ExitStack()as stack:
   stack.enter_context(patch.object(g,'load_base',lambda root:self.m));stack.enter_context(patch.object(g,'source_document',lambda *a:source));stack.enter_context(patch.object(g,'validate_source_plan',return_value=[]))
   for name,fn in [('source_authority',lambda root:'fixture'),('protected',lambda *a:(set(),set())),('quiet',lambda *a:None),('clients',lambda:(s3,{'account':self.m.ACCOUNT}))]:stack.enter_context(patch.object(self.m,name,fn))
   def callback(d):return {'status':g.preserve(self.r,doc,outname),'artifact_paths':list((self.r/outname).glob('*.json'))}
   receipt=run_action(self.r,'engineering-command',['fixture'],callback,inputs=[plan])
  self.assertEqual(receipt['status'],'SUCCEEDED');self.assertEqual(self.p.read_bytes(),self.raw);self.assertEqual(len(s3.gets),1);self.assertFalse((self.r/outname/'0.gz').exists());self.assertTrue(any(x['path'].endswith('0.DONE.json')for x in receipt['outputs']))

 def test_changed_tool_review_refused_before_action_or_unlink(self):
  doc={'fixture':True};review={'status':'ROOT_APPROVED_EXACT_MAIN_GZIP_PRESERVED_CACHE_RECLAIM','outer_plan_sha256':self.m.sha(g.encode(doc)),'tool_ref':{'path':'foreign','bytes':1,'sha256':'0'*64},'preservation_terminal_ref':{}}
  with patch.object(self.m,'reference',return_value={'path':'expected-tool','bytes':1,'sha256':'1'*64}),self.assertRaisesRegex(ValueError,'DISTINCT_ROOT'):g.validate_proof(self.r,self.m,doc,{},review)
  self.assertEqual(self.p.read_bytes(),self.raw)
 def test_failed_get_retains_own_stage_and_original(self):
  source={'rows':[self.row],'source_freeze_sha256':'fixture','protected_refs':[],'ack_relative':'evidence/control/stop-resumed.json'}
  with contextlib.ExitStack()as stack:
   stack.enter_context(patch.object(g,'load_base',lambda root:self.m));stack.enter_context(patch.object(g,'source_document',lambda *a:source));stack.enter_context(patch.object(g,'validate_source_plan',return_value=[]));stack.enter_context(patch.object(g,'decoded_get',side_effect=ValueError('GET_FAILED_FIXTURE')))
   for name,fn in [('native_lock',lambda *a:contextlib.nullcontext()),('source_authority',lambda root:'fixture'),('protected',lambda *a:(set(),set())),('quiet',lambda *a:None),('clients',lambda:(S3(),{'account':self.m.ACCOUNT}))]:stack.enter_context(patch.object(self.m,name,fn))
   with self.assertRaisesRegex(ValueError,'GET_FAILED'):g.preserve(self.r,{'fixture':True},g.TX+'/failed')
  self.assertEqual(self.p.read_bytes(),self.raw);self.assertTrue((self.r/g.TX/'failed/0.gz').exists());self.assertFalse((self.r/g.TX/'failed/TERMINAL.json').exists())


 def test_only_allocation_ignored_every_other_identity_field_strict(self):
  st=self.row['stat'];self.assertTrue(g.identity_equal(dict(st,allocated_bytes=st['allocated_bytes']+4096),st))
  for key,value in st.items():
   if key=='allocated_bytes':continue
   with self.subTest(key=key):self.assertFalse(g.identity_equal(dict(st,**{key:value+1}),st))
 def test_encode_with_gauge_only_drift_records_observations(self):
  original=self.m.metadata;planned=dict(self.row,stat=dict(self.row['stat'],allocated_bytes=999999))
  result=g.compress_one(self.r,self.m,planned,self.r/'gauge.gz')
  self.assertEqual(result['allocation_before_encode']['archived_plan_allocated_bytes'],999999);self.assertEqual(result['allocation_after_encode']['current_observed_allocated_bytes'],original(self.p)['allocated_bytes']);self.assertEqual(result['original_sha256'],self.row['sha256'])
 def source_fixture(self):
  p=self.r/'target/debug/deps/a.rlib';p.parent.mkdir(parents=True);p.write_bytes(self.raw);st=self.m.metadata(p);st['flags']=32;old={'path':str(p.relative_to(self.r)),'sha256':g.digest(p)};done={'before':old,'sha256':old['sha256'],'after':dict(st)};dp=self.r/'done.json';dp.write_text(json.dumps(done));row={'path':old['path'],'bytes':len(self.raw),'sha256':old['sha256'],'stat':dict(st,allocated_bytes=st['allocated_bytes']+4096),'done_ref':self.m.reference(self.r,dp)};row['remote']={'bucket':self.m.BUCKET,'key':self.m.PREFIX+row['sha256'],'bytes':row['bytes'],'sha256':row['sha256']};plan={'schema':'FINITE_COMPILER_CACHE_S3_PLAN_V1','aws':{'profile':self.m.PROFILE,'account':self.m.ACCOUNT,'region':self.m.REGION,'bucket':self.m.BUCKET,'prefix':self.m.PREFIX},'rows':[row],'provenance':{},'protected_refs':[]};return p,st,old,plan
 def test_explicit_validator_gauge_positive_and_all_other_drifts(self):
  p,st,old,plan=self.source_fixture()
  with patch.object(self.m,'origin',return_value={'rows':[old]}),patch.object(self.m,'excluded_metadata',return_value=(set(),set())),patch.object(self.m,'metadata',return_value=st):
   obs=g.validate_source_plan(self.r,self.m,plan);self.assertNotEqual(obs[0]['archived_plan_allocated_bytes'],obs[0]['current_observed_allocated_bytes'])
   for key,value in st.items():
    if key=='allocated_bytes':continue
    with self.subTest(key=key),patch.object(self.m,'metadata',return_value=dict(st,**{key:value+1})),self.assertRaisesRegex(ValueError,'SOURCE_STAT_CHANGED'):g.validate_source_plan(self.r,self.m,plan)
   with patch.object(self.m,'excluded_metadata',return_value=({p},set())),self.assertRaisesRegex(ValueError,'PROTECTED'):g.validate_source_plan(self.r,self.m,plan)
   bad=dict(plan,schema='foreign')
   with self.assertRaisesRegex(ValueError,'PLAN_IDENTITY'):g.validate_source_plan(self.r,self.m,bad)
   p.write_bytes(b'changed')
   with self.assertRaisesRegex(ValueError,'SOURCE_HASH'):g.validate_source_plan(self.r,self.m,plan)


 def test_real_lsof_all_closed_and_open_first_middle_last_batches(self):
  paths=[]
  for i in range(65):
   p=self.r/f'lsof-{i}';p.write_bytes(b'tiny');paths.append(p)
  g.quiet_batched(paths)
  for index in [0,32,64]:
   with self.subTest(index=index),paths[index].open('rb')as opened:
    self.assertFalse(opened.closed)
    with self.assertRaisesRegex(ValueError,'ACTIVE_FILE'):g.quiet_batched(paths)
 def test_batched_lsof_compiler_and_cli_errors_failclosed(self):
  from types import SimpleNamespace as NS
  for results,error in [([NS(returncode=1,stdout='',stderr='')],'PS_FAILURE'),([NS(returncode=0,stdout='123 /path/rustc',stderr='')],'ACTIVE_COMPILER'),([NS(returncode=0,stdout='',stderr=''),NS(returncode=2,stdout='',stderr='bad')],'LSOF_FAILURE'),([NS(returncode=0,stdout='',stderr=''),NS(returncode=1,stdout='unexpected',stderr='')],'LSOF_FAILURE')]:
   with self.subTest(error=error),patch.object(g.subprocess,'run',side_effect=results),self.assertRaisesRegex(ValueError,error):g.quiet_batched([self.p])
 def test_batches_cover_all_paths_with_exact_argv(self):
  from types import SimpleNamespace as NS
  paths=[self.r/str(i)for i in range(65)]
  with patch.object(g.subprocess,'run',side_effect=[NS(returncode=0,stdout='',stderr='')]+[NS(returncode=1,stdout='',stderr='')]*3)as runner:g.quiet_batched(paths)
  calls=runner.call_args_list[1:];self.assertEqual([len(c.args[0])-2 for c in calls],[32,32,1]);self.assertEqual([p for c in calls for p in c.args[0][2:]],[str(p)for p in paths]);self.assertTrue(all(c.args[0][:2]==['/usr/sbin/lsof','-nP']for c in calls))
 def test_only_initial_quiet_changes_from_v2_ast(self):
  import ast
  old=(HERE.parent/'compiler-cache-gzip-s3-preservation-candidate-v2/gzip_cache.py').read_text();current=(HERE/'gzip_cache.py').read_text();normalized=current.replace('re,subprocess,sys','re,sys').replace("quiet_batched([m.safe(root,r['path'])for r in rows])","m.quiet([m.safe(root,r['path'])for r in rows])")
  parsed=ast.parse(normalized);parsed.body=[n for n in parsed.body if not isinstance(n,ast.FunctionDef)or n.name!='quiet_batched'];self.assertEqual(ast.dump(parsed),ast.dump(ast.parse(old)))

if __name__=='__main__':unittest.main()
