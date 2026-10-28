import unittest,json,io,hashlib,tempfile,pathlib,copy
from unittest.mock import Mock,patch
import test_fault_wire as wire
import fault_archive as a
from fault_contract import canonical
class FullGetTests(unittest.TestCase):
 def run_fixture(self,partial=False,change=None):
  sid,d,t,assign,docs,b,req,out,client=wire.WireTests().fixture(partial);d.update(record_type='DISPATCH',attempt_id=sid);t.update(record_type='OUTCOME',attempt_id=sid,dispatch_sha256=hashlib.sha256(canonical(d)+b'\n').hexdigest());b['session_prefix']='sessions'
  with tempfile.TemporaryDirectory()as tmp:
   root=pathlib.Path(tmp).resolve();objects={};e={}
   for role,doc in docs.items():
    suffix={'START':'START.json','END':'END.json','CLOSE':'CLOSE.json','job0':'jobs/job-00000000.json','result0':'results/job-00000000.json'}[role];raw=canonical(doc);key='sessions/'+sid+'/'+suffix;objects[key]=raw
    if role in('START','END','CLOSE'):e[role.lower()+'_full_get']={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'etag':'"etag"','version_id':None}
   ep=root/'terminal-evidence.json';ep.write_bytes(canonical(e));t.update(evidence_path=ep.name,evidence_sha256=hashlib.sha256(ep.read_bytes()).hexdigest())
   calls=[]
   def get(**kw):
    calls.append(kw);raw=objects[kw['Key']]
    if change=='truncated':return {'ContentLength':len(raw)+1,'ETag':'"etag"','Body':io.BytesIO(raw)}
    if change=='tampered'and kw['Key'].endswith('START.json'):raw=raw.replace(b'"auditor"',b'"foreign"')
    return {'ContentLength':len(raw),'ETag':'"etag"','Body':io.BytesIO(raw)}
   s3=Mock();s3.get_object.side_effect=get
   if change:
    with self.assertRaises(Exception):a.audit(root,root/'proof',s3,b,[d,t],assign,req,out,client)
   else:
    result=a.audit(root,root/'proof',s3,b,[d,t],assign,req,out,client);self.assertEqual(result['query_ids'],list(req));self.assertEqual(len(result['objects']),5);self.assertEqual(len(calls),5);self.assertEqual(result['lambda_invocations'],0);self.assertTrue(all(calls[i].get('IfMatch')=='"etag"'for i in(0,3,4)))
 def test_actual_production_result_validator_full_get_complete(self):self.run_fixture(False)
 def test_actual_production_result_validator_full_get_expected_partial(self):self.run_fixture(True)
 def test_truncated_or_changed_terminal_objects_fail(self):
  for change in('truncated','tampered'):
   with self.subTest(change=change):self.run_fixture(False,change)
if __name__=='__main__':unittest.main()
