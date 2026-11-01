import json,tempfile,unittest,importlib.util
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('v2fixtures',Path(__file__).with_name('test_cache_s3.py'));f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f);m=f.m
class ReceiptCases(f.Fixture):
 def tamper_receipts(self,change):
  self.preserve();ref=m.reference(self.root,self.root/m.TX/'preserve/TERMINAL.json');ap=self.root/self.action_ref['path'];a=json.loads(ap.read_bytes());sp=ap.with_name('started.json');started=json.loads(sp.read_bytes());change(a,started);ap.write_bytes(m.encode(a));sp.write_bytes(m.encode(started));self.action_ref=m.reference(self.root,ap);return ref
 def test_wrong_tool_same_filename_inputs_rejected(self):
  ref=self.tamper_receipts(lambda a,s:[x['inputs'][0].update(sha256='0'*64)for x in (a,s)])
  with self.assertRaisesRegex(ValueError,'PRESERVATION_TOOL_AND_EXACT_PLAN_INPUTS'):m.reclaim(self.root,self.doc,ref,self.review(ref),m.TX+'/reclaim')
  self.assertTrue(self.p.exists())
 def test_wrong_plan_inputs_rejected(self):
  ref=self.tamper_receipts(lambda a,s:[x['inputs'][1].update(sha256='0'*64)for x in (a,s)])
  with self.assertRaisesRegex(ValueError,'PRESERVATION_TOOL_AND_EXACT_PLAN_INPUTS'):m.reclaim(self.root,self.doc,ref,self.review(ref),m.TX+'/reclaim')
 def test_forged_terminal_unjoined_started_rejected(self):
  ref=self.tamper_receipts(lambda a,s:a.update(started_utc_ns=a['started_utc_ns']+1))
  with self.assertRaisesRegex(ValueError,'PRESERVATION_STARTED_TERMINAL_JOIN'):m.reclaim(self.root,self.doc,ref,self.review(ref),m.TX+'/reclaim')
 def test_nonproduction_argv_rejected_even_rehashed(self):
  ref=self.tamper_receipts(lambda a,s:[x.update(argv=['python3','other.py','--execute-preserve'])for x in (a,s)])
  with self.assertRaisesRegex(ValueError,'PRESERVATION_EXACT_NATIVE_ARGV'):m.reclaim(self.root,self.doc,ref,self.review(ref),m.TX+'/reclaim')
class ManifestCases(unittest.TestCase):
 def test_actual_manifest_shape(self):
  # Exact current shape incl two Lambda logical destinations, not minimal{}.
  root=Path(__file__).resolve().parents[3];manifest=json.loads((root/'evidence/build/manifest.json').read_bytes())
  with tempfile.TemporaryDirectory()as d:
   paths=m.build_host_paths(Path(d).resolve(),manifest)
   self.assertEqual(len(paths),2);self.assertTrue(all(not str(p).startswith('/opt/')for p in paths));self.assertTrue(any(p.name=='worker.zip'for p in paths))
 def test_known_key_changed_value_and_unknown_absolute_refuse(self):
  with tempfile.TemporaryDirectory()as d:
   for v in ({'extension_install_path':'/opt/FOREIGN'},{'surprise_path':'/opt/FOREIGN'},{'worker_package_path':'/opt/worker.zip'}):
    with self.assertRaises(ValueError):m.build_host_paths(Path(d).resolve(),v)
 def test_sealed_gate_locator_refused_before_receipt_read(self):
  with tempfile.TemporaryDirectory()as d:
   root=Path(d).resolve();p=root/'evidence/gates/build.json';p.parent.mkdir(parents=True);p.write_bytes(m.encode({'receipt_path':'evidence/sealed-reserve/actions/NO/terminal.json','receipt_sha256':'0'*64}))
   with self.assertRaisesRegex(ValueError,'SEALED_GATE_RECEIPT_REFUSED_BEFORE_READ'):m.public_gate_receipt(root,p)
 def test_public_sealed_projection_does_not_unseal(self):
  with tempfile.TemporaryDirectory()as d:
   root=Path(d).resolve();rp=root/'evidence/actions/fixture/terminal.json';rp.parent.mkdir(parents=True);rp.write_bytes(m.encode({'sensitivity':'SEALED_RESERVE','sealed_receipt':{'path':'never-read'}}));p=root/'evidence/gates/build.json';p.parent.mkdir(parents=True);p.write_bytes(m.encode({'receipt_path':str(rp.relative_to(root)),'receipt_sha256':m.digest(rp)}))
   with self.assertRaisesRegex(ValueError,'SEALED_GATE_NOT_UNSEALED'):m.public_gate_receipt(root,p)
