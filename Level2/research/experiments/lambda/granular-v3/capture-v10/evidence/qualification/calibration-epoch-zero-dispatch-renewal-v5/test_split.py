"""Isolated runtime-context seam; native generation and source references are real."""
import contextlib,importlib.util,json,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;s=importlib.util.spec_from_file_location('zero_split',H/'renew_zero.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
from deployment_generation import DeploymentGeneration
import calibration_epoch_runtime, deployment_generation
class Split(unittest.TestCase):
 def fixture(self,root):
  def put(name,value):
   p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(value);return m.ref(p)
  for name in ('evidence/control/stop-request.json','evidence/raw/calibration.jsonl','evidence/orders/calibration.json','config/campaign.json','evidence/source/freeze.json','evidence/build/manifest.json','evidence/qualification/telemetry-allocation-x86.json','python/current.py',calibration_epoch_runtime.BINDING):put(name,'new-current-'+name)
  for n in ('references','verify-local','freeze-source','build','inputs','input-heads','forecast','deploy','readiness','stress','platform-readiness','platform-stress','operator-mapping'):
   put('evidence/gates/'+n+'.json','{}');put('fixture-receipts/'+n+'.json','{}')
  originals={};snapshots={}
  for role in ('epoch','source_freeze_ref','build_manifest_ref','config_ref'):
   originals[role]={'path':'original/'+role,'bytes':3,'sha256':'a'*64};snapshots[role]=put('evidence/source/objects/'+role,'old-'+role)
  review=put('evidence/source/objects/review','actual-fixture-review')
  gen=DeploymentGeneration('a'*64,'b'*64,'c'*64,'d'*64,'old-runtime',root/'evidence/deployment/generations'/('a'*64)/('b'*64))
  bridge={'runtime_identity':m.generation_identity(gen),'controller_source_freeze_sha256':'e'*64,'controller_build_manifest_sha256':'f'*64,'cloud_admission':False}
  class C:
   document={'review_ref':review,'reference_map':[{'original':originals[k],'snapshot':snapshots[k]} for k in originals],'original_epoch_manifest_ref':originals['epoch']}
   manifest={k:originals[k] for k in ('source_freeze_ref','build_manifest_ref','config_ref')}
   def verify_current(self,cfg):return bridge
   def generation(self):return gen
   def mapped(self,r):return snapshots[next(k for k,v in originals.items() if v==r)]
  return gen,bridge,C(),snapshots
 def test_split_pins_bind_new_current_and_old_snapshots_not_mutable_originals(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve()
   with patch.object(m,'ROOT',root):
    gen,bridge,ctx,snapshots=self.fixture(root);tool=root/'tool.py';tool.write_bytes((H/'renew_zero.py').read_bytes())
    with patch.object(m,'__file__',str(tool)),patch.object(m,'configuration',return_value={}),patch.object(m,'require_gate',side_effect=lambda root,name:{'receipt_path':'fixture-receipts/'+name+'.json'}),patch.object(m,'reserve_guards',return_value=contextlib.nullcontext()),patch.object(calibration_epoch_runtime,'load_context',return_value=ctx),patch.object(m.controller,'build_artifact_path',return_value=root/'package'),patch.object(m.controller,'resolve_controller_generation',return_value=(gen,bridge)) as resolver:
     pins=m.prepare_pins();self.assertEqual(pins['runtime_identity']['source_freeze_sha256'],'a'*64);self.assertEqual(pins['controller_bridge']['controller_source_freeze_sha256'],'e'*64)
     paths={r['path'] for r in pins['source_context_refs']};self.assertIn('evidence/source/freeze.json',paths);self.assertTrue(all(r['path'] in paths for r in snapshots.values()));self.assertFalse(any(p.startswith('original/') for p in paths));self.assertEqual(resolver.call_args.kwargs['purpose'],'calibration')
     (root/'python/new.py').write_text('addition');self.assertNotEqual(m.prepare_pins(),pins)
 def test_deploy_requires_genuine_old_index_output_and_current_bridge(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve()
   with patch.object(m,'ROOT',root):
    gen,bridge,ctx,_=self.fixture(root);index=gen.directory/'index.json';index.parent.mkdir(parents=True);index.write_text('{}');receipt=root/'receipt.json';good={'outputs':[m.ref(index)],'result':{'controller_generation_bridge':bridge}};receipt.write_text(json.dumps(good))
    with patch.object(m,'require_gate',return_value={'receipt_path':'receipt.json'}),patch.object(m,'split_context',return_value=(gen,bridge,[])),patch.object(deployment_generation,'load_generation_index',return_value={'generation':m.generation_identity(gen)}),patch.object(deployment_generation,'generation_index_path',return_value=index):
     self.assertEqual(m.fresh_deploy_required({})['generation_index_ref'],m.ref(index))
     for bad in ({'outputs':[],'result':good['result']},{'outputs':good['outputs'],'result':{'controller_generation_bridge':dict(bridge,controller_source_freeze_sha256='0'*64)}}):
      receipt.write_text(json.dumps(bad))
      with self.assertRaises(ValueError):m.fresh_deploy_required({})
 def test_mismatched_resolver_fails_before_gate_or_call(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve()
   with patch.object(m,'ROOT',root):
    gen,bridge,ctx,_=self.fixture(root)
    with patch.object(calibration_epoch_runtime,'load_context',return_value=ctx),patch.object(m.controller,'build_artifact_path',return_value=root/'package'),patch.object(m.controller,'resolve_controller_generation',return_value=(gen,dict(bridge,cloud_admission=True))):
     with self.assertRaisesRegex(ValueError,'RESOLVER_JOIN'):m.split_context({})
if __name__=='__main__':unittest.main()
