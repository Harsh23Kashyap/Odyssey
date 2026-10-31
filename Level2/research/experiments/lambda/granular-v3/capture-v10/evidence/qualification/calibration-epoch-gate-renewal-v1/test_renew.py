import hashlib,importlib.util,json,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;s=importlib.util.spec_from_file_location('renewal',H/'renew.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Renewal(unittest.TestCase):
 def test_help_no_writes(self):
  with tempfile.TemporaryDirectory() as d:
   r=subprocess.run([sys.executable,'-B',str(H/'renew.py'),'--help'],cwd=d,capture_output=True,text=True)
   self.assertEqual(r.returncode,0);self.assertEqual(list(Path(d).iterdir()),[])
 def test_non_json_source_hash_checked_without_parsing(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();(root/'source.py').write_bytes(b'import hashlib\n')
   with patch.object(m,'ROOT',root):
    ref=m.reference(root/'source.py');self.assertEqual(m.checked(ref),b'import hashlib\n');(root/'source.py').write_bytes(b'changed')
    with self.assertRaisesRegex(ValueError,'PIN_CHANGED'):m.checked(ref)
 def test_historical_changed_input_needs_exact_snapshot(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();action=root/'evidence/actions/test';action.mkdir(parents=True);source=root/'controller.py';source.write_bytes(b'new');old=hashlib.sha256(b'old').hexdigest();saved=action/'saved';saved.write_bytes(b'old')
   terminal={'status':'SUCCEEDED','inputs':[{'path':str(source),'sha256':old}],'outputs':[]};(action/'terminal.json').write_text(json.dumps(terminal));(action/'input-snapshots.json').write_text(json.dumps([{'path':str(source),'sha256':old,'archived_path':'evidence/actions/test/saved'}]))
   with patch.object(m,'ROOT',root):
    pins={'prior_gates':{'inputs':{'terminal':m.reference(action/'terminal.json')}}};proof=m.old_terminal(pins,'inputs');self.assertEqual(proof['changed_inputs_recovered_from_snapshots'],['evidence/actions/test/saved']);saved.write_bytes(b'bad')
    with self.assertRaisesRegex(ValueError,'OLD_INPUT_SNAPSHOT_CHANGED'):m.old_terminal(pins,'inputs')
if __name__=='__main__':unittest.main()
