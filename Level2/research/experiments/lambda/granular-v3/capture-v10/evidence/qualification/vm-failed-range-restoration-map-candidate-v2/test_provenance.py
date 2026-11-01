import unittest,tempfile,json,hashlib,copy
from pathlib import Path
from unittest.mock import patch
import mapper
class Provenance(unittest.TestCase):
 def fixture(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);r=Path(t.name).resolve()
  def put(path,value,raw=False):
   p=r/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(value if raw else json.dumps(value,sort_keys=True).encode());return {'path':path,'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
  original=put('original',bytes(range(80)),True);sparse=bytearray(80);rows=[];etag='opaque';spec=[]
  for i in range(5):
   start=i*16;end=start+15;spec.append([i,start,end]);n=16 if i==1 else 4;sparse[start:start+n]=bytes(range(start,start+n))
   a=put(f'run/range-{i:04d}-started.json',{'request':{'Range':f'bytes={start}-{end}'}});b=put(f'run/range-{i:04d}-response.json',{'ContentRange':f'bytes {start}-{end}/80','ContentLength':16,'ETag':etag,'VersionId':'v','ResponseMetadata':{'HTTPStatusCode':206,'RetryAttempts':0,'RequestId':'r'}})
   term={'index':i,'start':start,'end':end,'bytes':16,'sha256':hashlib.sha256(bytes(range(start,end+1))).hexdigest()}if i==1 else {'index':i,'status':'FAILED_RANGE_NOT_RETRIED','completed_prefix_bytes':4,'type':'ValueError','message':'PEER_RANGE_FAILED'}
   c=put(f'run/range-{i:04d}-'+('finished.json'if i==1 else'failure.json'),term);rows.append({'index':i,'started':a,'response':b,'terminal':c})
  put('run/sparse',bytes(sparse),True);intent=put('run/intent.json',{'ranges':spec,'head_identity':{'ETag':etag,'VersionId':'v'}});failure=put('run/failure.json',{'status':'FAILED_FRESH_RANGE_RECOVERY_NO_SUCCESS_OR_UNLINK','finished_range_ids':[1]})
  ranges=put('protocol/ranges.py',b'# original protocol',True);tool=put('protocol/recover.py',("RANGES_SHA='"+ranges['sha256']+"'\n# RANGE_SOURCE_CHANGED\n").encode(),True)
  old=put('subject.json',{'tool_ref':tool,'range_tool_ref':ranges,'archive_ref':original});review=put('review.json',{'status':'ROOT_APPROVED_EXACT_FRESH_RANGE_VM_READ_RECOVERY_NOT_UNLINK','subject_ref':old,'tool_ref':tool,'range_tool_ref':ranges})
  argv=['python',tool['path'],'recover','--subject',old['path'],'--subject-sha256',old['sha256'],'--review',review['path'],'--output','run'];out=put('action/out',b'',True);err=put('action/err',b'failed',True);action={}
  for k,d in [('started',{'action_id':'id','argv':argv}),('terminal',{'schema_version':3,'status':'FAILED','exit_code':1,'action_id':'id','argv':argv}),('child_started',{'argv':argv}),('child_exit',{'argv':argv,'exit_code':1,'stdout_sha256':out['sha256'],'stderr_sha256':err['sha256']})]:action[k]=put('action/'+k+'.json',d)
  action.update(stdout=out,stderr=err)
  s={'original_object_ref':original,'sparse_path':'run/sparse','protocol_refs':[tool,ranges],'recovery_authority':{'subject_ref':old,'review_ref':review,'tool_ref':tool,'range_tool_ref':ranges},'expected_argv':argv,'action':action,'intent_ref':intent,'failure_ref':failure,'range_rows':rows,'expected_started_ranges':5}
  return r,s,put
 def test_full_generate(self):
  r,s,_=self.fixture();v=mapper.generate(r,s);self.assertEqual(len(v['ranges']),5);self.assertEqual(v['logical_bytes'],80)
 def test_rehashed_metadata_bad_cli(self):
  r,s,_=self.fixture();s['expected_argv'][s['expected_argv'].index('--subject-sha256')+1]='0'*64;self.assertRaisesRegex(ValueError,'CLI_CHAIN',mapper.generate,r,s)
 def test_unknown_range_file(self):
  r,s,put=self.fixture();put('run/range-0099-failure.json',{});self.assertRaisesRegex(ValueError,'UNKNOWN_OR_MISSING',mapper.generate,r,s)
 def test_body_mutation(self):
  r,s,_=self.fixture();p=r/s['sparse_path'];b=bytearray(p.read_bytes());b[7]=1;p.write_bytes(b);self.assertRaisesRegex(ValueError,'NONZERO_UNKNOWN',mapper.generate,r,s)
 def test_source_mutation(self):
  r,s,_=self.fixture();(r/'protocol/ranges.py').write_bytes(b'changed');self.assertRaisesRegex(ValueError,'REF',mapper.generate,r,s)
 def test_identity_mutation(self):
  r,s,_=self.fixture();real=mapper.identity;calls={}
  def identity(p):
   v=real(p);p=Path(p)
   if p.name=='sparse':
    calls[p]=calls.get(p,0)+1
    if calls[p]>2:return (*v[:4],v[4]+1)
   return v
  with patch.object(mapper,'identity',identity):self.assertRaisesRegex(ValueError,'IDENTITY_CHANGED',mapper.generate,r,s)
if __name__=='__main__':unittest.main()
