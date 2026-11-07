from __future__ import annotations
import importlib.util, json, sys, tempfile, unittest
from unittest import mock
from pathlib import Path
HERE=Path(__file__).resolve().parent
SCRIPT=HERE/'emit_graph_pack_v3.py'
spec=importlib.util.spec_from_file_location('emit_graph_pack_v3_test',SCRIPT)
mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

class EmitterV3Tests(unittest.TestCase):
 def copy_preflight(self,root):
  target=root/mod.PREFLIGHT_REL; target.parent.mkdir(parents=True,exist_ok=True)
  target.write_bytes((HERE/'preflight_v2.py').read_bytes())
  return target

 def test_default_cap_is_graph_issuer_cap_not_granular_directory(self):
  self.assertEqual(mod.CAP,mod.HERE.parents[2])

 def test_explicit_root_reaches_manifest_under_that_root(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); self.copy_preflight(root)
   manifest_path=root/'Q/test/input.json'; manifest_path.parent.mkdir(parents=True); raw=b'{"schema":"wrong"}\n'; manifest_path.write_bytes(raw)
   cap_path=root/mod.CAP_BOOT; cap_path.parent.mkdir(parents=True); cap_path.write_bytes(b'{}\n')
   wrong_default=Path(td)/'other'; wrong_default.mkdir()
   old=mod.CAP; mod.CAP=wrong_default
   try:
    argv=['emit_graph_pack_v3.py','--root',str(root),'--manifest','Q/test/input.json','--manifest-sha256',mod.sha(raw),'--cap-bootstrap-sha256',mod.sha(b'{}\n'),'--preview']
    with mock.patch.object(sys,'argv',argv):
     with self.assertRaisesRegex(Exception,'MANIFEST_SCHEMA'):
      mod.main()
   finally: mod.CAP=old
   self.assertFalse((root/mod.PACK).exists())

 def test_default_root_reaches_cap_manifest_and_fails_closed_on_schema(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); self.copy_preflight(root)
   manifest=root/'Q/test/input.json'; manifest.parent.mkdir(parents=True); raw=b'{"schema":"wrong"}\n'; manifest.write_bytes(raw)
   cap=root/mod.CAP_BOOT; cap.parent.mkdir(parents=True); cap.write_bytes(b'{}\n')
   old=mod.CAP; mod.CAP=root
   try:
    argv=['emit_graph_pack_v3.py','--manifest','Q/test/input.json','--manifest-sha256',mod.sha(raw),'--cap-bootstrap-sha256',mod.sha(b'{}\n'),'--preview']
    with mock.patch.object(sys,'argv',argv):
     with self.assertRaisesRegex(Exception,'MANIFEST_SCHEMA'):
      mod.main()
   finally: mod.CAP=old
   self.assertFalse((root/mod.PACK).exists())

 def test_preflight_compiles_exact_pinned_source_not_stale_pyc(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); target=self.copy_preflight(root)
   cache=target.parent/'__pycache__'; cache.mkdir(); (cache/'preflight_v2.cpython-314.pyc').write_bytes(b'not-a-valid-pyc')
   module,raw=mod.load_preflight(root)
   self.assertEqual(mod.sha(raw),mod.PREFLIGHT_SHA)
   self.assertTrue(callable(module.validate_manifest))

 def test_preflight_source_drift_refuses(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); target=self.copy_preflight(root); target.write_bytes(target.read_bytes()+b'\n# drift\n')
   with self.assertRaisesRegex(mod.Refusal,'PREFLIGHT_PIN'):
    mod.load_preflight(root)


 def test_positive_docs_use_explicit_root_and_emit_only_q_members(self):
  from unittest import mock
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); unrelated=root/'global-cap'; unrelated.mkdir()
   owner_raw=mod.read_actual(mod.CAP,mod.OWNER,64*1024)
   owner_path=root/mod.OWNER; owner_path.parent.mkdir(parents=True); owner_path.write_bytes(owner_raw)
   owner_ref=mod.ref(mod.OWNER,owner_raw)
   bridge={
    'schema':'runtime99-controller-bridge-candidate-v2',
    'status':'RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_CANDIDATE_V2_NOT_ACTIVE',
    'parent_runtime':mod.PARENT,'controller_patch_paths':['python/campaign.py'],
    'current_runtime_identity_unchanged':True,'predecessor_551_rows_eligible':False,
    'new_measurements_claimed':False,'campaign_admission':False,'deployment_authorized':False,
    'scientific_qualification_reuse':False,
   }
   bridge_raw=mod.canon(bridge); bridge_ref=mod.ref(mod.TARGETS['bridge_candidate'],bridge_raw)
   paths=sorted(mod.CAP_PRODUCTION_PATHS)
   g={
    'bridge_candidate':bridge,'bridge_candidate_raw':bridge_raw,'bridge_candidate_ref':bridge_ref,
    'owner_ref':owner_ref,
    'continuity':{'contract_ref':{'path':'contract','bytes':1,'sha256':'1'*64},'verifier_ref':{'path':'verifier','bytes':1,'sha256':'2'*64},'result_ref':{'path':'result','bytes':1,'sha256':'3'*64}},
    'refs':{'source_transition_candidate_ref':{'path':'source-candidate','bytes':1,'sha256':'4'*64},'source_transition_root_review_ref':{'path':'source-review','bytes':1,'sha256':'5'*64},'successor_freeze_ref':{'path':'freeze','bytes':1,'sha256':'6'*64},'successor_build_candidate_ref':{'path':'build','bytes':1,'sha256':'7'*64}},
    'closure_ref':{'path':'closure','bytes':1,'sha256':'8'*64},'closure_review_ref':{'path':'closure-review','bytes':1,'sha256':'9'*64},
    'manifest_ref':{'path':'manifest','bytes':1,'sha256':'a'*64},'preflight_ref':{'path':'preflight','bytes':1,'sha256':'c'*64},'source_patch_paths':paths,
    'source_patch_map':{path:{'after':{'bytes':10+i,'sha256':format(i+1,'064x')}} for i,path in enumerate(paths)},
    'cap_bootstrap':{'schema':'readiness-cell-cap-extension-three-cell-candidate-v5','status':'OWNER_APPROVED_ROOT_REVIEW_PENDING','scope':{'cells':[]}},
    'cap_bootstrap_raw':b'{"schema":"bootstrap"}\\n',
   }
   decision_ref={'path':'Q/decision.json','bytes':1,'sha256':'b'*64}
   with mock.patch.object(mod,'CAP',unrelated):
    docs,descriptor=mod.make_docs(root,g,decision_ref,'2026-11-07T00:00:00+00:00')
   self.assertEqual(len(docs),8)
   for rel,body in docs.items():
    self.assertTrue(rel.startswith(mod.PACK+'/'))
    if rel in (mod.PACK+'/beforeimages/bootstrap-cap-candidate-v5.json',mod.PACK+'/pack-descriptor-v1.json'):
     continue
    data=json.loads(body)
    self.assertIn(data.get('status'),{'RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_CANDIDATE_V2_NOT_ACTIVE','ROOT_REVIEWED_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_V2','ACTIVE_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_V2','OWNER_APPROVED_ROOT_REVIEW_PENDING','ROOT_REVIEWED_READINESS_THREE_CELL_CAP_EXTENSION_V5','ACTIVE_FOR_THREE_CELL_CAP_EXTENSION_V5'})
   mod.emit(root,docs)
   self.assertFalse((root/mod.TARGETS['bridge_candidate']).exists())
   descriptor=json.loads((root/(mod.PACK+'/pack-descriptor-v1.json')).read_bytes())
   self.assertEqual(descriptor['status'],'Q_ONLY_PLANNED_NOT_INSTALLED')
   self.assertEqual(set(x['canonical_path'] for x in descriptor['planned_targets'].values()),set(mod.TARGETS.values()))
   self.assertTrue(all(x['sha256'] and x['bytes']>0 for x in descriptor['planned_targets'].values()))

if __name__=='__main__': unittest.main()
