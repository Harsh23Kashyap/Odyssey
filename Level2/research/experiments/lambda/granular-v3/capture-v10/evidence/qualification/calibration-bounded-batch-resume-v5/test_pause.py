"""Synthetic exact-empty predecessor and native-policy seams; no actual validators."""
import contextlib,copy,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
s=importlib.util.spec_from_file_location('cache_pause_runner',Path(__file__).with_name('resume_batch.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Pause(unittest.TestCase):
 def args(self):
  raw=b'synthetic-checkpoint\n';ids=['synthetic-'+str(i)for i in range(232)];h=m.digest(raw);result={'block':'calibration','new_attempts':0,'reason':'VERIFIED_ARCHIVE_OR_LOCAL_HEADROOM_REQUIRES_RECOVERY','retry_allowed':False,'state':'PAUSED_LOCAL_ARCHIVE_CACHE'}
  a={'status':'INDEPENDENTLY_VERIFIED_BOUNDED_BATCH_ZERO_DISPATCH_LOCAL_ARCHIVE_CACHE_PAUSE','next_batch_authorized':False,'retry_allowed':False,'outcomes':[],'new_attempt_ids':[],'native_result':result,'ledger_checkpoint_ref':{'bytes':len(raw),'sha256':h},'subject_sha256':'synthetic'}
  t={'status':'COMPLETED','ack_removed':True,'stop_request_unchanged':True,'error':None,'new_attempt_ids':[],'before_dispatch_count':232,'after_dispatch_count':232,'after_ledger_sha256':h,'subject_sha256':'synthetic'}
  i={'before_dispatches':ids,'before_ledger_sha256':h,'subject_sha256':'synthetic'};n={'schema_version':3,'status':'SUCCEEDED','operation':'calibration','exit_code':0,'result':result}
  return a,t,i,n,raw,ids
 def test_exact_empty_pause_no_samples(self):self.assertTrue(m.validate_empty_pause(*self.args()))
 def test_failed_or_nonempty_or_retry_or_changed_checkpoint_refused(self):
  for mode in ('failed','nonempty','retry','typedzero','newids','raw','fakeoutcomes','cleanup','beforeids'):
   a=list(copy.deepcopy(self.args()))
   if mode=='failed':a[1]['status']='FAILED'
   elif mode=='nonempty':a[3]['result']['new_attempts']=1
   elif mode=='retry':a[3]['result']['retry_allowed']=True
   elif mode=='typedzero':a[3]['result']['new_attempts']=False
   elif mode=='newids':a[1]['new_attempt_ids']=['x']
   elif mode=='raw':a[4]+=b'foreign'
   elif mode=='fakeoutcomes':a[0]['outcomes']=[{'application_ms':0}]
   elif mode=='cleanup':a[1]['ack_removed']=False
   else:a[2]['before_dispatches']=['other']*232
   with self.subTest(mode=mode),self.assertRaises(ValueError):m.validate_empty_pause(*a)
 def test_current_cache_and_floor_checked_readonly(self):
  for mode in ('okay','over','low','disabled'):
   with tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve();calls=[]
    native=types.SimpleNamespace(policy=lambda r,c:None if mode=='disabled'else{'min_free_bytes':100},original_proof_allocation=lambda r,v:{'trace_allowance_bytes':10,'approved_total_bytes':16},_lock=lambda r:contextlib.nullcontext(),_manifests=lambda*r,**k:[],_local_usage=lambda*r:(11 if mode=='over'else 5,0),shutil=types.SimpleNamespace(disk_usage=lambda r:types.SimpleNamespace(free=99 if mode=='low'else 101)))
    with patch.dict(sys.modules,{'remote_archive':native}):
     if mode=='okay':self.assertTrue(m.require_restored_cache(root,{})['cache_policy'])
     else:
      with self.assertRaises(ValueError):m.require_restored_cache(root,{})
if __name__=='__main__':unittest.main()
