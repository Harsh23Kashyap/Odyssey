"""Synthetic raw proof + mocked child only; real native action receipt semantics."""
import copy,hashlib,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import adapter as a
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'python'))
import actions
class Adapter(unittest.TestCase):
 def fixture(self,root):
  def put(name,value):
   path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(canonical(value));return a.reference(root,path)
  def canonical(v):return (json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
  proof=root/a.PROOF;proof.mkdir(parents=True);out=root/'adapter';out.mkdir();(proof/'validate.py').write_text('# synthetic child fixture, never executed\n')
  r=put('review.json',{});pointer=put('pointer.json',{'review_ref':r});composition=put('composition.json',{});build=put('build.json',{});artifact=put('package.bin',{})
  freeze=put('evidence/source/freeze.json',{'SYNTHETIC_ONLY':True});bound={'current_source_sha256':freeze['sha256'],'bundle_inventory_ref':composition,'genuine_pointer_ref':pointer,'genuine_source_review_ref':r};put(a.BOUND,bound)
  inv=put(a.PROOF+'/inventory.json',{'files':[a.reference(root,proof/'validate.py')]})
  mapping={'src/file'+str(i):'a'*64 for i in range(24413)};h=hashlib.sha256(a.canonical(mapping)).hexdigest();passes=[{'pass':i,'native_input_files':24413,'native_map_sha256':h,'current_map_sha256':'current','runtime_map_sha256':'old','projected_map_sha256':'projection'} for i in (1,2)]
  raw={'status':a.STATUS,'passes':passes,'source_freeze_sha256':bound['current_source_sha256'],'composition_inventory_sha256':composition['sha256'],'actual_genuine_64_review_pointer':pointer,'actual_review_ref':r,'current_build_manifest_ref':build,'artifact_refs':{'package':artifact},'real_installed_source_build_qualification_or_gate_admission_claimed':False,'active_source_modified':False,'native_build_cloud_sdk_calls':0}
  def child(*args):put(a.PROOF+'/native-input-map.json',mapping);put(a.PROOF+'/result.json',raw)
  return proof,out,bound,raw,mapping,inv,child
 def test_real_action_outputs_and_descriptor(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();proof,out,bound,raw,mapping,inv,child=self.fixture(root)
   with patch.object(a,'HERE',out),patch.object(a,'INVENTORY_SHA',inv['sha256']),patch.object(a,'BOUND_SHA',hashlib.sha256((root/a.BOUND).read_bytes()).hexdigest()),patch.object(actions,'subprocess_checked',side_effect=child):terminal=a.run(root)
   self.assertEqual(terminal['status'],'SUCCEEDED');self.assertEqual(len(terminal['outputs']),3);tr=a.reference(root,root/'evidence/actions'/terminal['action_id']/'terminal.json');dr=a.reference(root,out/'derived-equality.json');
   with patch.object(a,'BOUND_SHA',hashlib.sha256((root/a.BOUND).read_bytes()).hexdigest()):descriptor=a.descriptor(root,tr,dr)
   self.assertEqual(descriptor['proof_artifact_ref'],dr)
   import importlib.util
   protocol_path=ROOT/'evidence/qualification/granular-source-installation-tool-v4/protocol.py';spec=importlib.util.spec_from_file_location('actual_installer_proof_protocol',protocol_path);protocol=importlib.util.module_from_spec(spec);spec.loader.exec_module(protocol)
   dp=root/'descriptor.json';dp.write_text(json.dumps(descriptor));protocol.validate_projected_proof(root,a.reference(root,dp),bound['bundle_inventory_ref'],bound['genuine_pointer_ref'])
 def test_descriptor_composition_pointer_source_raw_map_and_terminal_tamper(self):
  for mode in ('composition','pointer','source','raw','map','terminal'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve();proof,out,bound,raw,mapping,inv,child=self.fixture(root)
    with patch.object(a,'HERE',out),patch.object(a,'INVENTORY_SHA',inv['sha256']),patch.object(a,'BOUND_SHA',hashlib.sha256((root/a.BOUND).read_bytes()).hexdigest()),patch.object(actions,'subprocess_checked',side_effect=child):terminal=a.run(root)
    terminal_path=root/'evidence/actions'/terminal['action_id']/'terminal.json';tr=a.reference(root,terminal_path);dr=a.reference(root,out/'derived-equality.json')
    if mode in ('composition','pointer'):
     bound['bundle_inventory_ref' if mode=='composition' else 'genuine_pointer_ref']['sha256']='0'*64;(root/a.BOUND).write_text(json.dumps(bound))
    elif mode=='source':(root/'evidence/source/freeze.json').write_text('changed')
    elif mode=='raw':(proof/'result.json').write_text('changed')
    elif mode=='map':(proof/'native-input-map.json').write_text('changed')
    else:
     terminal['outputs']=[dr];terminal_path.write_text(json.dumps(terminal));tr=a.reference(root,terminal_path)
    with patch.object(a,'BOUND_SHA',hashlib.sha256((root/a.BOUND).read_bytes()).hexdigest()):
     with self.assertRaises(ValueError):a.descriptor(root,tr,dr)
 def test_bad_counts_map_source_and_passes_refused(self):
  for mode in ('count','map','source','passes'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve();proof,out,bound,raw,mapping,inv,child=self.fixture(root);child()
    if mode=='count':raw['passes'][0]['native_input_files']=1
    elif mode=='map':mapping['src/file0']='changed'
    elif mode=='source':raw['source_freeze_sha256']='wrong'
    else:raw['passes']=raw['passes'][:1]
    (proof/'result.json').write_text(json.dumps(raw));(proof/'native-input-map.json').write_text(json.dumps(mapping))
    with self.assertRaises(ValueError):a.derive(root,proof/'result.json',proof/'native-input-map.json',bound)
 def test_child_failure_records_real_failed_terminal_no_derived(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();proof,out,bound,raw,mapping,inv,child=self.fixture(root)
   with patch.object(a,'HERE',out),patch.object(a,'INVENTORY_SHA',inv['sha256']),patch.object(a,'BOUND_SHA',hashlib.sha256((root/a.BOUND).read_bytes()).hexdigest()),patch.object(actions,'subprocess_checked',side_effect=RuntimeError('ANOTHER_OPERATION_IS_ACTIVE')):
    with self.assertRaisesRegex(RuntimeError,'ANOTHER_OPERATION'):a.run(root)
   terminals=list((root/'evidence/actions').glob('*/terminal.json'));self.assertEqual(len(terminals),1);self.assertEqual(json.loads(terminals[0].read_text())['status'],'FAILED');self.assertFalse((out/'derived-equality.json').exists())
 def test_existing_partial_output_refused(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();proof,out,bound,raw,mapping,inv,child=self.fixture(root);(proof/'native-input-map.json').write_text('partial')
   with patch.object(a,'HERE',out),patch.object(a,'INVENTORY_SHA',inv['sha256']),patch.object(a,'BOUND_SHA',hashlib.sha256((root/a.BOUND).read_bytes()).hexdigest()):
    with self.assertRaisesRegex(ValueError,'EXISTING_OR_PARTIAL'):a.run(root)
if __name__=='__main__':unittest.main()
