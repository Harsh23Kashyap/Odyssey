from pathlib import Path
import importlib.util,io,json,shutil,tempfile,unittest
HERE=Path(__file__).resolve().parent;ROOT=next(p for p in HERE.parents if (p/'python/controller.py').is_file())
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
d=load('empty_fullget_driver_tested',HERE/'run_bounded_readiness.py');c=load('empty_fullget_collector_tested',HERE/'collect_empty_session.py')
class FakeS3:
 def __init__(self,items):self.items=items;self.calls=[];self.partial=False
 def get_object(self,**args):
  self.calls.append(args);raw=self.items[args['Key']];return {'Body':io.BytesIO(raw),'ContentLength':len(raw),'ETag':'"fixture"','VersionId':'v1','ResponseMetadata':{'HTTPStatusCode':206 if self.partial else 200},**({'ContentRange':'bytes 0-10/20'} if self.partial else {})}
class EmptyFullGet(unittest.TestCase):
 def fixture(self,root):
  p=root/'python/archive_auditor_binding.json';p.parent.mkdir();shutil.copyfile(ROOT/'python/archive_auditor_binding.json',p);binding=json.loads(p.read_bytes())['binding'];sid=d.EMPTY_SESSION_ID;prefix=binding['session_prefix'].rstrip('/')+'/'+sid
  start={'schema_version':1,'session_id':sid,'auditor_source_sha256':d.AUDITOR_SOURCE_SHA256,'auditor_code_sha256':d.AUDITOR_PACKAGE_SHA256,'session_source_sha256':d.AUDITOR_SESSION_SOURCE_SHA256,'audit_request_id':'fixture-request','max_jobs':64};end={'schema_version':1,'session_id':sid,'auditor_code_sha256':d.AUDITOR_PACKAGE_SHA256,'session_source_sha256':d.AUDITOR_SESSION_SOURCE_SHA256,'audit_request_id':'fixture-request','status':'CLOSED','error_code':None,'next_job_number':0,'jobs_succeeded':0,'jobs_failed':0};close={'schema_version':1,'session_id':sid,'next_job_number':0}
  items={prefix+'/'+role+'.json':d.json_bytes(value) for role,value in zip(('START','END','CLOSE'),(start,end,close))};metadata={'start_full_get':None}
  for role in ('END','CLOSE'):
   raw=items[prefix+'/'+role+'.json'];metadata[role.lower()+'_full_get']={'sha256':d.hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'etag':'"fixture"','version_id':'v1'}
  registry=root/'evidence/qualification/in-region-archive-auditor/job-registry.jsonl';registry.parent.mkdir(parents=True);registry.write_bytes(b'')
  class Controller:
   @staticmethod
   def read_records(path):return [json.loads(line) for line in Path(path).read_bytes().splitlines() if line]
  return binding,metadata,items,Controller,prefix
 def test_fresh_start_missing_original_proof_valid_and_bad_objects_rejected(self):
  for variant in ('valid','missing','wrong-source','nonzero','partial-response','assigned-job'):
   with self.subTest(variant=variant),tempfile.TemporaryDirectory() as temp:
    root=Path(temp).resolve();binding,metadata,items,controller,prefix=self.fixture(root);s3=FakeS3(items)
    if variant=='missing':del items[prefix+'/START.json']
    if variant=='wrong-source':obj=json.loads(items[prefix+'/START.json']);obj['auditor_source_sha256']='wrong';items[prefix+'/START.json']=d.json_bytes(obj)
    if variant=='nonzero':
     obj=json.loads(items[prefix+'/END.json']);obj['jobs_succeeded']=1;obj['next_job_number']=1;items[prefix+'/END.json']=d.json_bytes(obj);raw=items[prefix+'/END.json'];metadata['end_full_get'].update(sha256=d.hashlib.sha256(raw).hexdigest(),bytes=len(raw))
    if variant=='partial-response':s3.partial=True
    if variant=='assigned-job':(root/'evidence/qualification/in-region-archive-auditor/job-registry.jsonl').write_bytes(d.json_bytes({'session_id':d.EMPTY_SESSION_ID}))
    if variant=='valid':
     report=c.collect(root,Path('proof/empty'),d,controller,{},metadata,binding,s3);self.assertFalse(report['original_start_full_get_available']);self.assertEqual(len(s3.calls),3);self.assertEqual(report['lambda_invocations'],0);self.assertTrue((root/'proof/empty/proof.json').is_file());self.assertNotIn('IfMatch',s3.calls[0]);self.assertEqual(s3.calls[1]['VersionId'],'v1')
    else:
     with self.assertRaises((d.DriverError,KeyError)):c.collect(root,Path('proof/empty'),d,controller,{},metadata,binding,s3)
     self.assertFalse((root/'proof/empty/proof.json').exists())
 def test_synthetic_blob_is_not_fullget_proof(self):
  with tempfile.TemporaryDirectory() as temp:
   with self.assertRaisesRegex(d.DriverError,'NOT_MACHINE_AUDITED'):d.validate_empty_session_audit(Path(temp),None,{'status':'SYNTHETIC_FULLGET_PROOF'},{},{})
if __name__=='__main__':unittest.main()
