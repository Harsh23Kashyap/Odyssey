"""Synthetic pin fixtures; no actual root validator or native admission called."""
import json,tempfile,hashlib,types,unittest
from pathlib import Path
from unittest.mock import patch
import runner as r
class Current(unittest.TestCase):
 def test_generic_not_calibration(self):
  r.verify_generic_generation(types.SimpleNamespace(source_freeze_sha256=r.GENERIC,build_manifest_sha256='223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8'))
  for source,build in [('4e8948db357c6e29fa2fbd9aa475eb16279c967c7cf1ee48d98bcabcc3b2df74','227b0c339735577ad80aeee187f54f04adf05dbfa7d442afd5715105976b382e'),(r.GENERIC,'0'*64)]:
   with self.assertRaisesRegex(ValueError,'GENERIC8E'):r.verify_generic_generation(types.SimpleNamespace(source_freeze_sha256=source,build_manifest_sha256=build))
 def test_fresh_context_tamper_and_symlink_refuse(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();p=root/'python/controller.py';p.parent.mkdir();p.write_bytes(b'synthetic')
   ref={'path':'python/controller.py','bytes':9,'sha256':r.digest(b'synthetic')};pins=root/'evidence/qualification/pins.json';pins.parent.mkdir(parents=True);raw=r.encoded({'references':[ref]});pins.write_bytes(raw)
   with patch.object(r,'PINS',str(pins.relative_to(root))),patch.object(r,'PINS_SHA',r.digest(raw)):
    self.assertEqual(r.verify_context_pins(root)['references'],[ref]);p.write_bytes(b'changed')
    with self.assertRaises(ValueError):r.verify_context_pins(root)
    p.unlink();p.symlink_to(pins)
    with self.assertRaisesRegex(ValueError,'SYMLINK'):r.verify_context_pins(root)
 def test_v4_and_previous_overhead_crashdirs_block(self):
  for name in ('calibration-bounded-batch-v4','overhead-fault-bounded-batch-v1','overhead-fault-bounded-batch-v2','overhead-fault-bounded-batch-v3'):
   with tempfile.TemporaryDirectory()as t:
    root=Path(t);(root/'evidence/control'/name/'unfinished').mkdir(parents=True)
    with self.assertRaisesRegex(ValueError,'UNFINISHED'):r.require_clean(root)
if __name__=='__main__':unittest.main()
