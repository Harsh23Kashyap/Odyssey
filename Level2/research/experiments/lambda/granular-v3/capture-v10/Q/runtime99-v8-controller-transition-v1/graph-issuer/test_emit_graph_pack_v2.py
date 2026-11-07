from __future__ import annotations
import importlib.util, json, tempfile, unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
SCRIPT=HERE/'emit_graph_pack_v2.py'
spec=importlib.util.spec_from_file_location('emit_graph_pack_v2_test',SCRIPT)
mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

class PackEmitterTests(unittest.TestCase):
 def test_rejects_path_escape_and_symlink(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); (root/'link').symlink_to(root,target_is_directory=True)
   with self.assertRaisesRegex(mod.Refusal,'PATH_INVALID'):
    mod.safe_path(root,'../outside')
   with self.assertRaisesRegex(mod.Refusal,'PATH_SYMLINK'):
    mod.safe_path(root,'link/file')

 def test_emit_only_accepts_candidate_pack_members(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); target='evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v2/bridge-candidate-v2.json'
   member=mod.PACK+'/proposed/'+target
   mod.emit(root,{member:b'{}\n'})
   self.assertEqual((root/member).read_bytes(),b'{}\n')
   self.assertFalse((root/target).exists())
   with self.assertRaisesRegex(mod.Refusal,'OUTPUT_ALREADY_EXISTS'):
    mod.emit(root,{member:b'{}\n'})

 def test_emit_rejects_any_canonical_target_member(self):
  with tempfile.TemporaryDirectory() as td:
   with self.assertRaisesRegex(mod.Refusal,'OUTPUT_SCOPE'):
    mod.emit(Path(td),{mod.TARGETS['bridge_candidate']:b'{}\n'})

 def test_decision_must_bind_exact_inputs_and_no_install_authority(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); emitter=root/mod.EMITTER; emitter.parent.mkdir(parents=True); emitter.write_bytes(b'emitter')
   manifest={'path':'Q/input.json','bytes':7,'sha256':'a'*64}
   cap={'path':mod.CAP_BOOT,'bytes':5,'sha256':'b'*64}
   g={'manifest_ref':manifest,'preflight_ref':{'path':'Q/preflight.py','bytes':1,'sha256':'c'*64}}
   decision={'schema':mod.DECISION_SCHEMA,'status':mod.DECISION_STATUS,'mode':'Q_ONLY_CANDIDATE_PACK_EMISSION',
    'manifest_ref':manifest,'preflight_ref':g['preflight_ref'],'emitter_ref':mod.ref(mod.EMITTER,b'emitter'),'cap_bootstrap_candidate_ref':cap,
    'planned_target_paths':mod.TARGETS,'candidate_pack_path':mod.PACK,'reviewed_utc':'2026-11-07T12:00:00Z',
    'authority':{'candidate_pack_emission':True,'canonical_writes':False,'activation_installed':False,
     'deployment_authorized':False,'campaign_admission':False,'cloud_calls':False,'query_invoked':False},'reviewed_by':'root'}
   bad=dict(decision); bad['authority']=dict(decision['authority'],canonical_writes=True)
   d=root/'decision.json'; raw=mod.canon(bad); d.write_bytes(raw)
   with self.assertRaisesRegex(mod.Refusal,'ROOT_DECISION_AUTHORITY'):
    mod.validate_decision(root,'decision.json',mod.sha(raw),g,cap)
   self.assertFalse((root/mod.PACK).exists())
   raw=mod.canon(decision); d.write_bytes(raw)
   got,_,_=mod.validate_decision(root,'decision.json',mod.sha(raw),g,cap)
   self.assertEqual(got,raw)

 def test_only_utc_root_review_time_is_accepted(self):
  self.assertTrue(mod.parse_utc('2026-11-07T12:00:00Z').endswith('+00:00'))
  with self.assertRaisesRegex(mod.Refusal,'DECISION_TIME_NOT_UTC'):
   mod.parse_utc('2026-11-07T12:00:00+05:30')

if __name__=='__main__': unittest.main()
