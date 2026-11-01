import importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE));import issuer as a,cli
class Tests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.r=Path(self.t.name).resolve()
 def put(self,p,b):
  q=self.r/p;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(b);return {'path':p,'bytes':len(b),'sha256':a.sha(b)}
 def test_manifest_exact_live_sealed_source_and_receipt_input(self):
  ref=self.put('python/sealed_reserve.py',b'# ordinary source');reader=a.Reader(self.r)
  with self.assertRaises(ValueError):reader.read(ref)
  reader.register_sources({'artifacts':[dict(ref,archived_path='evidence/source/objects/'+ref['sha256'])]});self.assertEqual(reader.read(ref),b'# ordinary source');self.assertEqual(reader.claimed(ref['path'],ref['sha256']),ref)
  for bad in (dict(ref,sha256='0'*64),dict(ref,bytes=999)):
   with self.assertRaisesRegex(ValueError,'EXACT_SOURCE_REFERENCE'):reader.read(bad)
  alias=self.r/'python/sealed_alias.py';alias.symlink_to(self.r/ref['path']);other=dict(ref,path='python/sealed_alias.py');reader.register_sources({'artifacts':[dict(other,archived_path='evidence/source/objects/'+ref['sha256'])]})
  with self.assertRaisesRegex(ValueError,'SYMLINK'):reader.read(other)
 def test_malicious_frozen_data_entry_never_permits_sealed(self):
  ref={'path':'evidence/sealed-store/body','bytes':1,'sha256':'a'*64};reader=a.Reader(self.r);reader.register_sources({'artifacts':[dict(ref,archived_path='evidence/source/objects/'+ref['sha256'])]})
  with self.assertRaisesRegex(ValueError,'SEALED'):reader.path(ref['path'])
  ref={'path':'python/sealed_source.py','bytes':1,'sha256':'a'*64}
  with self.assertRaisesRegex(ValueError,'CONTENT_ADDRESS'):reader.register_sources({'artifacts':[dict(ref,archived_path='evidence/raw/reserve.jsonl')]})
 def test_presend_calls_typed_validator_no_unknown_waiver(self):
  calls=[];module=types.ModuleType('presend_resolution');module.validate=lambda r,t,d:calls.append((r,t,d));t={'outcome':'PROVEN_NONEXECUTION_BEFORE_SEND'};d={'attempt_id':'a'}
  with patch.dict(sys.modules,{'presend_resolution':module}):a.validate_resolution(self.r,t,d)
  self.assertEqual(calls,[(self.r,t,d)])
  with self.assertRaisesRegex(ValueError,'UNSUPPORTED'):a.validate_resolution(self.r,{'outcome':'UNKNOWN'},{})
 def test_real_presend_validator_rejects_forged_typed_row(self):
  actual=HERE.parents[2]/'python/presend_resolution.py';s=importlib.util.spec_from_file_location('original_typed_validator',actual);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
  with self.assertRaises(ValueError):m.validate(self.r,{'record_type':'RESOLUTION','outcome':'PROVEN_NONEXECUTION_BEFORE_SEND','attempt_cap_refunded':True},{})
 def test_real_cli_inspect_parser_and_context_mutation(self):
  import subprocess
  packet=Path(a.__file__).resolve().parent;refs=[]
  for name in ('cli.py','issuer.py','automatic.py'):
   ref=self.put('packet/'+name,(packet/name).read_bytes());refs.append(dict(ref,path=name))
  inv=self.put('packet/inventory.json',a.encoded({'files':refs}));ctx=self.put('context.json',b'{}');rv=self.put('resolver.json',b'{}');br=self.put('bridge/bridge.py',b'# fixture');bi=self.put('bridge/inventory.json',a.encoded({'files':[dict(br,path='bridge.py')]}));args=[sys.executable,'-B',str(self.r/'packet/cli.py'),'--root',str(self.r),'--context-ref',json.dumps(ctx),'--resolver-ref',json.dumps(rv),'--inventory-ref',json.dumps(inv),'--bridge-inventory-ref',json.dumps(bi),'--inspect'];result=subprocess.run(args,capture_output=True,text=True);self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(json.loads(result.stdout)['status'],'EXACT_CONTEXT_RESOLVER_SOURCE_BINDINGS_CHECKED_NOT_ADMISSION');(self.r/'context.json').write_bytes(b'changed');result=subprocess.run(args,capture_output=True,text=True);self.assertNotEqual(result.returncode,0);self.assertIn('REFERENCE_CHANGED',result.stderr)
 def test_hashbound_cli_inputs_mutation_and_source_coverage(self):
  # Actual inventory/context loader with tiny copied producer files, not native action.
  packet=Path(a.__file__).resolve().parent;relative=str(packet.relative_to(HERE.parents[2]));root=HERE.parents[2]
  # Use temporary source paths with executing path seam only; immutable loader checks actual hashes.
  p=self.r/'source';p.mkdir();refs=[]
  for name in ('cli.py','issuer.py','automatic.py'):
   ref=self.put('source/'+name,(packet/name).read_bytes());refs.append(dict(ref,path=name))
  inv=self.put('source/inventory.json',a.encoded({'files':refs}));ctx=self.put('context.json',a.encoded({'block':'confirmation_current'}));resolver=self.put('resolver.json',b'{}');br=self.put('bridge/bridge.py',b'# fixture');bi=self.put('bridge/inventory.json',a.encoded({'files':[dict(br,path='bridge.py')]}))
  with patch.object(cli,'__file__',str(p/'cli.py')):
   reader,*_=cli.checked_inputs(self.r,ctx,resolver,inv,bi);(self.r/'context.json').write_bytes(b'changed')
   with self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):reader.recheck()
   with self.assertRaises(ValueError):cli.checked_inputs(self.r,ctx,resolver,inv,bi)
if __name__=='__main__':unittest.main()
