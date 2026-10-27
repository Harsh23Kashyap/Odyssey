"""Exercise the real script import boundary in a new, unmasked interpreter."""
from pathlib import Path
import json,os,shutil,subprocess,sys,tempfile,unittest
HERE=Path(__file__).resolve().parent
class FreshProcess(unittest.TestCase):
 def exercise(self,wrapper_path=None,expect_failure=False):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();package=root/'evidence/qualification/postresponse-transport-v17';package.mkdir(parents=True);python=root/'python';python.mkdir();(root/'config').mkdir();(root/'config/campaign.json').write_text(json.dumps({'campaign_id':'fixture'}))
   for name in ('transport_entrypoint.py','postresponse_scope.py','retry_verifier.py','session_s3_proxy.py','lambda_metadata.py'):shutil.copyfile(wrapper_path if name=='transport_entrypoint.py' and wrapper_path else HERE/name,package/name)
   (python/'actions.py').write_text("def run_action(root,operation,argv,function,**kwargs):\n return {'action_id':'fixture','status':'SUCCEEDED','result':function(root)}\n")
   (python/'remote_archive.py').write_text("def verify_remote_reference(*args,**kwargs):raise AssertionError('no archive operation expected')\n")
   (python/'controller.py').write_text("def create_archive_auditor_client(*args):raise AssertionError('no auditor expected')\ndef session_clients(*args):raise AssertionError('no SDK expected')\noriginal_session_clients=session_clients\n")
   (python/'archive_auditor_session.py').write_text("canonical_bytes=None\nMAX_JOB_BYTES=1\n")
   (python/'boto3.py').write_text("raise AssertionError('AWS forbidden in fresh process fixture')\n")
   (python/'campaign.py').write_text('''from pathlib import Path
import json,sys

def configuration(root):return json.loads((Path(root)/'config/campaign.json').read_bytes())
if __name__=='__main__':
 import controller,remote_archive,session_s3_proxy,lambda_metadata
 assert type(remote_archive.verify_remote_reference).__name__=='PostResponseVerifier'
 assert controller.session_clients is not controller.original_session_clients
 assert Path(sys.path[0]).resolve()==Path(__file__).resolve().parent
 assert str(Path(session_s3_proxy.__file__).resolve().parent) not in sys.path
 assert str(Path(lambda_metadata.__file__).resolve().parent) not in sys.path
 remote_archive.verify_remote_reference.journal({'event':'FRESH_INSTALLED_FIRST_EVENT'})
 print('FRESH_INSTALLED_CONTEXT_ENTERED_WITH_DIRECT_TARGET_PATH')
''')
   env={k:v for k,v in os.environ.items() if k!='PYTHONPATH'}
   result=subprocess.run([sys.executable,str(package/'transport_entrypoint.py'),'--root',str(root),'--log',str(package/'runs/fixture/dns.jsonl'),'--',str(python/'campaign.py'),'--root',str(root),'stress','--limit','1'],cwd=root,env=env,capture_output=True,text=True,timeout=20)
   if expect_failure:
    self.assertNotEqual(result.returncode,0);self.assertIn('FileNotFoundError',result.stderr);self.assertIn('full-get-events.jsonl',result.stderr);return
   self.assertEqual(result.returncode,0,result.stderr);self.assertIn('FRESH_INSTALLED_CONTEXT_ENTERED_WITH_DIRECT_TARGET_PATH',result.stdout)
   eventpath=package/'runs/fixture/full-get-events.jsonl';events=[json.loads(line) for line in eventpath.read_bytes().splitlines()];self.assertEqual(events[0]['event'],'FRESH_INSTALLED_FIRST_EVENT')
 def test_actual_wrapper_first_journal_persists_after_helper_path_removed(self):self.exercise()
 def test_previous_v16_fails_same_first_event_regression(self):self.exercise(HERE.with_name('postresponse-transport-v16')/'transport_entrypoint.py',True)
if __name__=='__main__':unittest.main()
