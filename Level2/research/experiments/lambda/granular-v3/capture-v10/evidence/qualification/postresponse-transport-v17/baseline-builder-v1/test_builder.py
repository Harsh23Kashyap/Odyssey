import importlib.util,json,pathlib,tempfile,unittest
from unittest.mock import patch
HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('stress_pending_builder',HERE/'prepare_stress_baseline.py');builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
class BuilderTests(unittest.TestCase):
 def test_reserve_existence_and_symlink_stop_without_read(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=pathlib.Path(tmp).resolve();related=root/'related';cfg={'related_campaign_roots':['related']}
   builder.reserve_absent(root,cfg)
   p=related/'evidence/sealed-reserve/reserve.jsonl';p.parent.mkdir(parents=True);p.write_bytes(b'never read')
   with patch.object(pathlib.Path,'read_bytes',side_effect=AssertionError('no protected bytes read')):
    with self.assertRaisesRegex(RuntimeError,'RESERVE_LEDGER_EXISTS'):builder.reserve_absent(root,cfg)
   p.unlink();p.symlink_to(root/'missing')
   with patch.object(pathlib.Path,'read_bytes',side_effect=AssertionError('no protected target read')):
    with self.assertRaisesRegex(RuntimeError,'RESERVE_LEDGER_EXISTS'):builder.reserve_absent(root,cfg)
 def test_publish_is_fresh_pending_only_no_approval(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=pathlib.Path(tmp).resolve();package=root/'package';package.mkdir();value={'status':'PENDING_ROOT_REVIEW','reviewer':None,'expected_counters':{'global_dispatches':1},'preparation':{'planned_cell':'cell'}}
   with patch.object(builder,'PACKAGE',package):
    result=builder.publish(root,package/'fresh.json',value);self.assertFalse(result['baseline_admitted']);self.assertEqual(json.loads((package/'fresh.json').read_bytes())['status'],'PENDING_ROOT_REVIEW')
    with self.assertRaisesRegex(RuntimeError,'FRESH_BASELINE'):builder.publish(root,package/'fresh.json',value)
    with self.assertRaisesRegex(RuntimeError,'CANNOT_APPROVE'):builder.publish(root,package/'other.json',{**value,'status':'ROOT_REVIEWED_STRESS_BASELINE'})
    with self.assertRaisesRegex(RuntimeError,'FRESH_BASELINE'):builder.publish(root,root/'outside.json',value)
 def test_package_identity_drift_stops_before_production_import(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=pathlib.Path(tmp).resolve();package=root/'package';package.mkdir();(package/'candidate-identities.json').write_text('{}')
   original=__import__;calls=[]
   def imported(name,*a,**kw):
    if name in ('campaign','controller','boto3'):calls.append(name);raise AssertionError('import before package guard')
    return original(name,*a,**kw)
   with patch.object(builder,'PACKAGE',package),patch('builtins.__import__',side_effect=imported):
    with self.assertRaisesRegex(RuntimeError,'INDEX_CHANGED'):builder.prepare(root)
   self.assertEqual(calls,[])
 def test_private_counter_is_exact_reviewed_source_and_controller_unchanged(self):
  root=HERE.parents[3];self.assertEqual(builder.sha(root/builder.BUDGET_REL),builder.BUDGET_SHA);self.assertEqual(builder.sha(root/builder.CONTRACT_REL),builder.CONTRACT_SHA)
  self.assertEqual(builder.CONTEXT_SHA,'6225f3dd3f9066a927682b08216e500b807de5c880a4aeb44b3004e2d88b769d')
if __name__=='__main__':unittest.main()
