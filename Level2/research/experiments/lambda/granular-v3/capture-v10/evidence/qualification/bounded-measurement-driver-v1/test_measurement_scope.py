from pathlib import Path
import importlib.util,json,tempfile,unittest,copy
S=importlib.util.spec_from_file_location('stress_scope_tested',Path(__file__).with_name('audit_measurement_sessions.py'));a=importlib.util.module_from_spec(S);S.loader.exec_module(a);a.configure_phase('calibration')
class StressScopeTests(unittest.TestCase):
 def fixture(self,root):
  sid='session';aid='query';source='s'*64;request='request'
  dispatch={'record_type':'DISPATCH','attempt_id':sid,'source_manifest_sha256':source}
  terminal={'record_type':'OUTCOME','session_id':sid,'dispatch_sha256':a.sha_bytes(a.canonical(dispatch)+b'\n')}
  qd={'record_type':'DISPATCH','attempt_id':aid,'block':'calibration'};qo={'record_type':'OUTCOME','attempt_id':aid,'block':'calibration'}
  for rel,rows in ((a.STRESS_LEDGER_REL,[qd,qo]),(a.SESSION_LEDGER_REL,[dispatch,terminal])):
   p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b''.join(a.canonical(r)+b'\n' for r in rows))
  objects=[]
  values=[('START.json',{'session_id':sid,'auditor_source_sha256':source,'audit_request_id':request}),('jobs/0.json',{'session_id':sid,'job_number':0,'mode':'ANALYSIS','manifest':{'block':'calibration','audit_mode':'ANALYSIS','attempt_id':aid}}),('results/0.json',{'session_id':sid,'job_number':0,'mode':'ANALYSIS','audit_request_id':request}),('END.json',{'session_id':sid,'audit_request_id':request})]
  for name,doc in values:
   p=root/'objects'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(a.canonical(doc))
   objects.append({'key':'prefix/'+name,'path':str(p.relative_to(root)),'bytes':p.stat().st_size,'sha256':a.sha_file(p),'verification':'DOWNLOADED_FULL_OBJECT_SHA256'})
  refs=[{'attempt_id':aid,'job_number':0,'objects':objects[1:3],'query_dispatch_sha256':a.sha_bytes(a.canonical(qd)+b'\n'),'query_outcome_sha256':a.sha_bytes(a.canonical(qo)+b'\n')}]
  return dispatch,terminal,{'objects':objects,'job_refs':refs,'audit_request_id':request},{'source_sha256':source},{aid}
 def mutate_object(self,root,proof,index,field,value):
  item=proof['objects'][index];p=root/item['path'];doc=json.loads(p.read_bytes());doc[field]=value;p.write_bytes(a.canonical(doc));item.update(bytes=p.stat().st_size,sha256=a.sha_file(p))
 def test_scope_success_and_wrong_start_source_request_block_hash_order(self):
  for change in ('none','source','request','block','hash','order','dispatch','duplicate'):
   with self.subTest(change=change),tempfile.TemporaryDirectory() as temp:
    root=Path(temp);args=self.fixture(root);proof=args[2]
    if change=='source':self.mutate_object(root,proof,0,'auditor_source_sha256','wrong')
    if change=='request':self.mutate_object(root,proof,0,'audit_request_id','wrong')
    if change=='block':
     p=root/proof['objects'][1]['path'];doc=json.loads(p.read_bytes());doc['manifest']['block']='readiness';self.mutate_object(root,proof,1,'manifest',doc['manifest'])
    if change=='hash':proof['job_refs'][0]['query_outcome_sha256']='bad'
    if change=='order':proof['objects'][1:3]=reversed(proof['objects'][1:3])
    if change=='dispatch':args[1]['dispatch_sha256']='bad'
    if change=='duplicate':
     p=root/a.SESSION_LEDGER_REL;p.write_bytes(p.read_bytes()+a.canonical(args[1])+b'\n')
    if change=='none':self.assertEqual(a.validate_stress_scope(root,*args)['query_ids'],['query'])
    else:
     with self.assertRaises(a.TerminalAuditError):a.validate_stress_scope(root,*args)
if __name__=='__main__':unittest.main()
