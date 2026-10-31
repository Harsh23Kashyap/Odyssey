"""Real native subprocess/action records, synthetic raw proof, vanished interpreter."""
import hashlib,importlib.util,json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import verify_descriptor as v
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'python'));import actions
spec=importlib.util.spec_from_file_location('original_v3_test_fixture',ROOT/'evidence/qualification/granular-projection-native-action-adapter-v6/test_adapter.py');fixtures=importlib.util.module_from_spec(spec)
# Its import adapter must bind the exact frozen V3 implementation.
speca=importlib.util.spec_from_file_location('adapter',ROOT/'evidence/qualification/granular-projection-native-action-adapter-v6/adapter.py');a=importlib.util.module_from_spec(speca);sys.modules['adapter']=a;speca.loader.exec_module(a);spec.loader.exec_module(fixtures)
class Descriptor(unittest.TestCase):
 def setup(self,root):
  proof,out,bound,raw,mapping,inv,child=fixtures.Adapter().fixture(root);basefile=root/v.BASE/'adapter.py';basefile.parent.mkdir(parents=True);basefile.write_text('# synthetic source input only\n');interpreter=root/'ephemeral-python';interpreter.symlink_to(sys.executable);command=[str(interpreter),'-B',str(proof/'validate.py')]
  def body(directory):
   actions.subprocess_checked(command,root,directory,'projected-native-equality');child();result=a.derive(root,proof/'result.json',proof/'native-input-map.json',bound);actions.atomic_create_json(out/'derived-equality.json',result);return {'artifact_paths':[proof/'result.json',proof/'native-input-map.json',out/'derived-equality.json']}
  terminal=actions.run_action(root,'projected-native-equality',command,body,inputs=[basefile,proof/'validate.py',proof/'inventory.json',root/a.BOUND],why='SYNTHETIC descriptor provenance fixture, not native equality')
  interpreter.unlink();return a.reference(root,root/'evidence/actions'/terminal['action_id']/'terminal.json'),a.reference(root,out/'derived-equality.json'),bound
 def test_vanished_interpreter_records_validate_and_actual_consumer_roundtrip(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();tr,dr,bound=self.setup(root)
   with patch.object(v,'load_base',return_value=(a,{'files':[]})),patch.object(a,'BOUND_SHA',hashlib.sha256((root/a.BOUND).read_bytes()).hexdigest()),patch.object(sys,'executable','/different/verifier/python'):value=v.descriptor(root,tr,dr)
   self.assertFalse(value['execution_provenance']['recorded_interpreter_exists_now']);self.assertFalse(value['execution_provenance']['interpreter_recreated']);path=root/'descriptor.json';path.write_text(json.dumps(value));spec=importlib.util.spec_from_file_location('actual_installer_consumer',ROOT/'evidence/qualification/prequalification-controller-repair-installation-tool-v2/protocol.py');consumer=importlib.util.module_from_spec(spec);spec.loader.exec_module(consumer);consumer.validate_projected_proof(root,a.reference(root,path),bound['bundle_inventory_ref'],bound['genuine_pointer_ref'])
 def test_command_logs_and_original_frozen_input_tamper_fail(self):
  for mode in ('command','log','source','childexit'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory()as tmp:
    root=Path(tmp).resolve();tr,dr,bound=self.setup(root);directory=(root/tr['path']).parent
    if mode=='command':
     path=directory/'projected-native-equality-started.json';value=json.loads(path.read_bytes());value['argv'][0]='/changed/path';path.write_text(json.dumps(value))
    elif mode=='log':(directory/'projected-native-equality.stdout.log').write_text('tampered')
    elif mode=='source':(root/v.BASE/'adapter.py').write_text('changedsource')
    else:
     path=directory/'projected-native-equality-exit.json';value=json.loads(path.read_bytes());value['exit_code']=1;path.write_text(json.dumps(value))
    with patch.object(v,'load_base',return_value=(a,{'files':[]})),patch.object(a,'BOUND_SHA',hashlib.sha256((root/a.BOUND).read_bytes()).hexdigest()):
     with self.assertRaises(ValueError):v.descriptor(root,tr,dr)
if __name__=='__main__':unittest.main()
