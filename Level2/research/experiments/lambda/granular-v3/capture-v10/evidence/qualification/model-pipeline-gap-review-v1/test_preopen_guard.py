from pathlib import Path
import importlib.util,json,sys,tempfile,unittest
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path.insert(0,str(ROOT/'python'))
spec=importlib.util.spec_from_file_location('staged_models_preopen',HERE/'candidate/models.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Preopen(unittest.TestCase):
 def fixture(self,root):
  sealed=root/'sealed-reserve';sealed.mkdir();target=sealed/'fake-synthetic.jsonl';target.write_text('SYNTHETIC SENTINEL NEVER READ\n');alias=root/'ordinary-input.jsonl';alias.symlink_to(target);records=root/'discovery.jsonl';records.write_text(json.dumps({'block':'discovery','record_type':'OBSERVATION','attempt_id':'synthetic'})+'\n');return target,alias,records
 def forbid_target(self,target):
  original=Path.open
  def guarded(path,*a,**kw):
   if path.resolve()==target.resolve():raise AssertionError('SEALED_FIXTURE_CONTENT_OPENED')
   return original(path,*a,**kw)
  return patch.object(Path,'open',guarded)
 def test_direct_and_aliased_records_refuse_before_open(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();target,alias,records=self.fixture(root)
   with self.forbid_target(target):
    for p in (target,alias):
     with self.assertRaisesRegex(ValueError,'RESERVE_SEALED'):m.read_records(p)
 def test_every_cli_json_input_guard_precedes_content_open(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();target,alias,records=self.fixture(root)
   for flag,command in [('--input','freeze'),('--model','predict'),('--receipts','evaluate'),('--mapping','freeze'),('--aux-input','freeze'),('--cells','evaluate')]:
    with self.subTest(flag=flag),self.forbid_target(target):
     argv=['models.py',command,'--output',str(root/'result.json'),'--input',str(records),flag,str(alias)]
     with patch.object(sys,'argv',argv),self.assertRaisesRegex(ValueError,'RESERVE_SEALED'):m.main()
 def test_ancestor_symlink_alias_refuses_and_ordinary_alias_remains_valid(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();target,alias,records=self.fixture(root);link=root/'ordinary-directory';link.symlink_to(target.parent,target_is_directory=True)
   with self.forbid_target(target),self.assertRaisesRegex(ValueError,'RESERVE_SEALED'):m.read_records(link/target.name)
   safe=root/'ordinary-alias.jsonl';safe.symlink_to(records);self.assertEqual(m.read_records(safe)[0]['block'],'discovery')
 def test_implicit_cells_sidecar_alias_refuses_before_open(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();target,alias,records=self.fixture(root);sidecar=records.with_suffix('.cells.json');sidecar.symlink_to(target);model=root/'model.json';model.write_text('{}');receipts=root/'receipts.jsonl';receipts.write_text('')
   with self.forbid_target(target),patch.object(sys,'argv',['models.py','evaluate','--output',str(root/'out'),'--input',str(records),'--model',str(model),'--receipts',str(receipts)]),self.assertRaisesRegex(ValueError,'RESERVE_SEALED'):m.main()
 def test_safe_input_alias_preserves_lexical_adjacent_feasibility_sidecar(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();actual=root/'actual';actual.mkdir();records=actual/'data.jsonl';records.write_text(json.dumps({'block':'confirmation','record_type':'OBSERVATION','source_sha256':'synthetic'})+'\n');alias=root/'ordinary-alias.jsonl';alias.symlink_to(records);alias_cells=alias.with_suffix('.cells.json');alias_cells.write_text(json.dumps({'block':'confirmation','source_sha256':'synthetic','cells':{'chosen':'alias-adjacent'}}));records.with_suffix('.cells.json').write_text(json.dumps({'block':'confirmation','source_sha256':'synthetic','cells':{'chosen':'real-target-adjacent'}}));model=root/'model.json';model.write_text('{}');receipts=root/'receipts.jsonl';receipts.write_text('');out=root/'out.json';captured=[]
   def evaluate(bundle,rows,original,repetitions,feasibility):captured.append(feasibility);return {'synthetic':True}
   argv=['models.py','evaluate','--output',str(out),'--input',str(alias),'--model',str(model),'--receipts',str(receipts)]
   with patch.object(m,'evaluate',evaluate),patch.object(sys,'argv',argv):m.main()
   self.assertEqual(captured,[{'chosen':'alias-adjacent'}])
   sealed=root/'sealed-reserve';sealed.mkdir();target=sealed/'fake-sidecar.json';target.write_text('SYNTHETIC NEVER READ');alias_cells.unlink();alias_cells.symlink_to(target)
   with self.forbid_target(target),patch.object(m,'evaluate',side_effect=AssertionError('EVALUATE_CALLED')),patch.object(sys,'argv',argv),self.assertRaisesRegex(ValueError,'RESERVE_SEALED'):m.main()
 def test_legitimate_auxiliary_reference_and_output_are_preserved(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve()
   for name,block in [('discovery','discovery'),('auxiliary','auxiliary')]:
    p=root/(name+'.jsonl');p.write_text(json.dumps({'block':block,'record_type':'OBSERVATION'})+'\n');self.assertEqual(m.read_records(p)[0]['block'],block)
   ref=root/'reference.json';ref.write_text('{}');self.assertEqual(m.ordinary_model_path(ref),ref);output=root/'new-output.json';m.write_new(output,{'synthetic':True});self.assertTrue(output.is_file())
 def test_catalog_cli_refuses_directory_and_catalog_output_alias_before_planning(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();target,alias,records=self.fixture(root);dir_alias=root/'ordinary-data';dir_alias.symlink_to(target.parent,target_is_directory=True);binary=root/'binary';binary.write_text('synthetic');manifest=root/'manifest.json';manifest.write_text('{}')
   for command,method in [('plan-catalog','plan_catalog'),('auxiliary-plan-catalog','auxiliary_plan_catalog')]:
    for flag,value in [('--data-root',dir_alias),('--catalog-output',dir_alias/'new-catalog.json')]:
     argv=['models.py',command,'--binary',str(binary),'--manifest',str(manifest),'--output',str(root/'plans'),flag,str(value)]
     with self.subTest(command=command,flag=flag),patch.object(m,method,side_effect=AssertionError('PLANNING_CALLED')),patch.object(sys,'argv',argv),self.assertRaisesRegex(ValueError,'RESERVE_SEALED'):m.main()
 def test_direct_catalog_apis_guard_all_args_before_manifest_or_subprocess(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();target,alias,records=self.fixture(root);dir_alias=root/'ordinary-data';dir_alias.symlink_to(target.parent,target_is_directory=True);binary=root/'binary';binary.write_text('synthetic');manifest=root/'manifest.json';manifest.write_text('{}');data=root/'data';data.mkdir()
   import actions
   for fn in (m.plan_catalog,m.auxiliary_plan_catalog):
    for args in [(binary,manifest,dir_alias,root/'plans',None),(binary,manifest,data,root/'plans',dir_alias/'new.json'),(alias,manifest,data,root/'plans',None),(binary,alias,data,root/'plans',None)]:
     with self.subTest(function=fn.__name__),patch.object(actions,'subprocess_checked',side_effect=AssertionError('SUBPROCESS_CALLED')),self.forbid_target(target),self.assertRaisesRegex(ValueError,'RESERVE_SEALED'):fn(*args)
   self.assertEqual(m.ordinary_model_path(data,must_exist=False),data)
 def test_reserved_output_alias_and_source_mapping_paths_refuse(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();target,alias,records=self.fixture(root)
   with self.forbid_target(target),self.assertRaisesRegex(ValueError,'RESERVE_SEALED'):m.write_new(alias,{})
   with self.forbid_target(target),patch.object(sys,'argv',['models.py','validate-operator-mapping','--output',str(root/'out'),'--input',str(records),'--source-file',str(alias)]),self.assertRaisesRegex(ValueError,'RESERVE_SEALED'):m.main()
if __name__=='__main__':unittest.main()
