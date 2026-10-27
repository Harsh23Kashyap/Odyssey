import contextlib,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch,Mock
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path.insert(0,str(HERE));sys.path.insert(0,str(ROOT/'python'))
import prepare_pending_baseline as b,phase_supervisor as s,phase_adapter as helper,controller
class Builder(unittest.TestCase):
 def test_actual_dependency_wiring_and_pending_only_all_three_blocks(self):
  for block in b.BLOCKS:
   with tempfile.TemporaryDirectory()as t:
    root=Path(t);pkg=root/'package';pkg.mkdir();(pkg/'runtime-closure.json').write_text('{"files":{}}')
    for rel in ('config/campaign.json','python/controller.py',b.BUDGET_REL,b.CONTRACT_REL,'evidence/qualification/telemetry-allocation-x86.json'):
     p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('{}')
    camp=SimpleNamespace(__file__=str(root/'python/campaign.py'),configuration=lambda _:{} ,campaign_lock=lambda _:contextlib.nullcontext());ctr=SimpleNamespace(__file__=str(root/'python/controller.py'),shared_budget_lock=lambda *_:contextlib.nullcontext(),shared_budget_summary=lambda *_:{})
    actual_load=b.load;seen=[]
    def loader(name,path):
     seen.append(Path(path).name)
     if Path(path).name=='budget_adapter.py':return SimpleNamespace(load=lambda _:lambda *_:{})
     if Path(path).name=='phase_supervisor.py':return s
     if Path(path).name=='phase_adapter.py':return helper
     raise AssertionError(path)
    def collect(r,blk,cfg,cmp,view,sup,owner):
     self.assertIs(type(owner),helper.SupervisedReadinessDriver);self.assertIs(owner.controller,ctr);self.assertIs(sup,s);self.assertEqual(blk,block);return {'status':'PENDING_ROOT_REVIEW','reviewer':None}
    before=list(sys.path)
    with patch.object(b,'PACKAGE',pkg),patch.object(b,'INDEX_SHA',b.sha(pkg/'runtime-closure.json')),patch.object(b,'BUDGET_SHA',b.sha(root/b.BUDGET_REL)),patch.object(b,'CONTRACT_SHA',b.sha(root/b.CONTRACT_REL)),patch.object(b,'CONTEXT_SHA',b.sha(root/'evidence/qualification/telemetry-allocation-x86.json')),patch.object(b,'load',side_effect=loader),patch.object(b,'collect',side_effect=collect),patch.object(helper.SupervisedReadinessDriver,'_verify_code_pins',autospec=True)as pins,patch.dict(sys.modules,{'campaign':camp,'controller':ctr}):
     result=b.prepare(root,block);self.assertEqual(result['status'],'PENDING_ROOT_REVIEW');pins.assert_called_once()
    self.assertEqual(seen,['budget_adapter.py','phase_supervisor.py','phase_adapter.py']);self.assertEqual(sys.path,before);self.assertFalse((root/'evidence/control/stop-resumed.json').exists())
 def test_bad_phase_pending_baseline_and_publish_cannot_approve(self):
  with self.assertRaisesRegex(RuntimeError,'BLOCK_NOT_ALLOWED'):b.prepare(ROOT,'reserve')
  for block in b.BLOCKS:
   p=HERE/(block+'.pending.json')
   with patch.object(s,'load',side_effect=AssertionError('should not import')),self.assertRaisesRegex(RuntimeError,'PENDING_ROOT_REVIEW'):s.MeasurementSupervisor(ROOT,p,s.sha(p))
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();out=root/'builder';out.mkdir();value={'status':'PENDING_ROOT_REVIEW','reviewer':None,'block':'auxiliary','expected_counters':{},'preparation':{'attempt_allowance':8}}
   with patch.object(b,'HERE',out):
    report=b.publish(root,out/'fresh.json',value);self.assertFalse(report['baseline_admitted'])
    with self.assertRaises(RuntimeError):b.publish(root,out/'fresh.json',value)
    with self.assertRaisesRegex(RuntimeError,'CANNOT_APPROVE'):b.publish(root,out/'bad.json',{**value,'reviewer':'invented','status':'ROOT_REVIEWED_POSTQUALIFICATION_BASELINE'})
 def test_exact_closure_and_original_owner_codepins(self):
  self.assertEqual(b.sha(HERE/'runtime-closure.json'),b.INDEX_SHA)
  for rel,ref in json.loads((HERE/'runtime-closure.json').read_bytes())['files'].items():self.assertEqual(b.sha(HERE/rel),ref['sha256'])
  owner=object.__new__(helper.SupervisedReadinessDriver);owner.root=ROOT;owner.controller=controller;owner.qualification_sha=helper.QUALIFICATION_SHA256;owner._verify_code_pins()
if __name__=='__main__':unittest.main()
