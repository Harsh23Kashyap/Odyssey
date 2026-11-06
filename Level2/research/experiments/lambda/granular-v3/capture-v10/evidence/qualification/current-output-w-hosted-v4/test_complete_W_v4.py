import copy,hashlib,importlib.util,json,re,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).parent;ROOT=HERE.parents[2];OV=ROOT/'evidence/qualification/current-output-w-rebuild-v1/source-overlay-v3'
s=importlib.util.spec_from_file_location('full_W_v4',HERE/'hosted_w_driver_v4.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class CompleteW(unittest.TestCase):
 def test_actual_all_three_added_source_bodies_materialize_exactly(self):
  c=json.loads((HERE/'inputs-v4.json').read_bytes())
  with tempfile.TemporaryDirectory()as td:
   dest=Path(td).resolve();m.apply_source_additions(ROOT,dest,c)
   for rel,row in c['source_additions'].items():self.assertEqual(m.digest(dest/rel),row['sha256']);self.assertEqual((dest/rel).stat().st_mode&0o777,0o644)
 def test_addition_outside_exact_scope_or_overwrite_refuses(self):
  c=json.loads((HERE/'inputs-v4.json').read_bytes())
  with tempfile.TemporaryDirectory()as td:
   dest=Path(td).resolve();bad=copy.deepcopy(c);bad['source_additions']['src/other.rs']=next(iter(c['source_additions'].values()))
   with self.assertRaisesRegex(m.Refused,'EXACT_COMPLETE_W_ADDITIONS'):m.apply_source_additions(ROOT,dest,bad)
   self.assertEqual(list(dest.iterdir()),[]);m.apply_source_additions(ROOT,dest,c)
   with self.assertRaisesRegex(m.Refused,'NO_ADDITION_OVERWRITE'):m.apply_source_additions(ROOT,dest,c)
 def test_immutable99_fixture_projection_hashes_and_modes(self):
  c=json.loads((HERE/'inputs-v4.json').read_bytes());freeze=json.loads(m.pin(ROOT,c['freeze_ref']).read_bytes());self.assertEqual(c['freeze_ref']['sha256'],'99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084');rows={x['path']:x for x in freeze['artifacts']};self.assertEqual(len(c['fixture_source_refs']),47)
  for row in c['fixture_source_refs']:
   actual=c['fixture_source_body_refs'][row['path']];self.assertEqual(actual['sha256'],rows[row['path']]['sha256']);self.assertEqual(m.digest(m.pin(ROOT,actual)),row['sha256']);self.assertIn('immutable-current99/',actual['path'])
 def test_bootstrap_native_preflight_tests_precede_any_native_build(self):
  text=(HERE/'hosted_w_driver_v4.py').read_text();self.assertLess(text.index("'bootstrap-request-native-preflight-regressions'"),text.index("driver.build_commands(src,out,tool['tools'])[0]"));self.assertIn("'--bin','bootstrap','output_fixture_interface_'",text);self.assertIn("'--lib','auxiliary::tests::'",text);self.assertIn("(src,'/sources',True)",text);self.assertIn('PYTHONPATH=/sources/python',text);self.assertIn("'--source-root','/sources'",text)
 def test_actual_Request_accepts_full_fixture_field_set_and_catalog_joins(self):
  text=(OV/'src/bin/bootstrap.rs').read_text();request=re.search(r'struct Request \{(.*?)\n\}',text,re.S).group(1);self.assertIn('output_fixture: Option<OutputFixtureDescriptor>',request);self.assertIn('validate_archived_output_descriptor(&r, is_output)?;',text);self.assertIn('output_fixture_interface_real_six_positive_requests_deserialize_and_preflight',text);self.assertIn('output_fixture_interface_four_real_descriptor_mutations_refuse',text)
  descriptor=re.search(r'struct OutputFixtureDescriptor \{(.*?)\n\}',text,re.S).group(1);fields=set(re.findall(r'^    ([a-z0-9_]+):',descriptor,re.M));data=json.loads((OV/'config/w-output-interface-regression-cases-v1.json').read_bytes());catalog=json.loads((OV/'config/output-fixture-catalog.json').read_bytes());self.assertEqual(len(data['positive_requests']),6)
  for request in data['positive_requests']:
   f=request['output_fixture'];self.assertEqual(set(f),fields);self.assertEqual(request['inputs'],[]);entry=next(x for x in catalog['fixtures']if x['identity']==f['fixture_id']);self.assertEqual(f['sha256'],entry['artifact_sha256']);self.assertEqual(f['bytes'],entry['artifact_bytes']);self.assertEqual(f['row_count'],entry['row_count']);self.assertEqual(f['schema'],entry['schema']);self.assertEqual(f['logical_digest'],entry['logical_digest']);self.assertEqual(f['catalog_sha256'],hashlib.sha256((OV/'config/output-fixture-catalog.json').read_bytes()).hexdigest())
 def test_archived_path_no_SQL_and_new_boundary_sidecar_explicit(self):
  aux=(OV/'src/auxiliary.rs').read_text();body=aux[aux.index('pub async fn run_archived_output_fixture_only('):aux.index('pub async fn plan_only(')];self.assertNotIn('SessionContext',body);self.assertNotIn('execute_stream(',body);self.assertIn('&cell, None, None, None',body);self.assertIn('fn digest_window_mixed_nullable_types_preserve_window_boundaries',aux);self.assertIn('const ROUNDTRIP_ROW_WINDOW: usize = 128',aux)
  side=json.loads((OV/'config/w-output-event-catalog-v1.json').read_bytes());self.assertEqual(side['scope'],'W_ONLY_NOT_MAIN_FROZEN_CATALOG');self.assertEqual({x['name']for x in side['source_boundaries']},{'s3.output_fixture.read','s3.output_fixture.write','output.fixture.load_ipc_batch'})
if __name__=='__main__':unittest.main()
