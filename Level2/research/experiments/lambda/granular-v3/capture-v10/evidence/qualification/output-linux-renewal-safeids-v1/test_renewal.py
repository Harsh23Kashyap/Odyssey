import sys
sys.dont_write_bytecode=True
import json,tempfile,unittest,zipfile,shutil,copy,textwrap,re
from pathlib import Path
import prepare_renewal as r
HERE=Path(__file__).resolve().parent
class Test(unittest.TestCase):
 def test_new_context_only_and_original_cases_preserved(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();(root/'config').mkdir();capture=HERE.parents[2];shutil.copyfile(capture/'config/campaign.json',root/'config/campaign.json');templates=root/'evidence/qualification/output-linux-functional-v1';templates.mkdir(parents=True)
   for n in r.PINS:shutil.copyfile(HERE.parent/'output-linux-functional-v1'/n,templates/n)
   parent=root/'evidence/qualification/output-linux-renewal-safeids-v1';parent.mkdir();package=root/'evidence/build/package';package.mkdir(parents=True)
   elf=package/'elf';elf.write_bytes(b'\x7fELF\x02'+b'\0'*13+b'\x3e\x00'+b'syntheticfixture')
   with zipfile.ZipFile(package/'worker.zip','w') as z:z.writestr('bootstrap',elf.read_bytes())
   freeze=package/'freeze.json';freeze.write_text(json.dumps({'source_candidate_manifest_sha256':r.NEW_SOURCE}));(package/'build-manifest.json').write_text(json.dumps({'source_freeze_sha256':r.sha(freeze),'package_sha256':r.sha(package/'worker.zip')}))
   out=parent/'r6';proof=r.renew(root,elf,package,freeze,out);old=json.loads((templates/'fixture-plan-r4.json').read_bytes());new=json.loads((out/'fixture-plan-r6.json').read_bytes())
   expected=json.dumps(old['cases']).replace(r.OLD_PACKAGE,proof['package_sha256']).replace(r.OLD_ELF,proof['elf_sha256']).replace(r.OLD_SOURCE,r.NEW_SOURCE).replace(r.OLD_FREEZE,proof['source_freeze_sha256']).replace(r.OLD_BUILD,proof['build_manifest_sha256']);self.assertEqual(new['cases'],json.loads(expected));self.assertEqual(new['negative_cases'],old['negative_cases']);self.assertIn("safe_id='linux-negative-'+name.replace('_','-')",(out/'al2023_output_fixture_runner_r6.py').read_text());self.assertNotEqual(proof['elf_sha256'],r.OLD_ELF);self.assertIn('sys.dont_write_bytecode = True',(out/'al2023_output_fixture_runner_r6.py').read_text())
   namespace={'__file__':str(out/'prepare_guest_run_r6.py'),'__name__':'synthetic_import'};exec(compile((out/'prepare_guest_run_r6.py').read_bytes(),'generated-preparer','exec'),namespace);self.assertEqual(namespace['CAPTURE'],root);self.assertEqual(namespace['MIN_FREE'],32*1024**3);self.assertFalse(proof['local_vm_preparation_policy']['aws_dispatch_allowed']);self.assertEqual(proof['local_vm_preparation_policy']['aws_archive_cache_floor_bytes'],48*1024**3)
   runner=(out/'al2023_output_fixture_runner_r6.py').read_text()
   block=runner[runner.index('    base_case=cases[0]'):runner.index('    runtime_cases=cases+negatives')]
   env={'cases':new['cases'],'copy':copy};exec(textwrap.dedent(block),env)
   self.assertEqual([n['negative_case'] for n in env['negatives']],['bad_bytes','bad_rows','bad_schema','bad_digest','corrupt_full_get'])
   for n in env['negatives']:
    self.assertRegex(n['request_id'],r'^[A-Za-z0-9-]{1,128}$');self.assertEqual(n['request_id'],n['request']['attempt_id']);self.assertTrue(n['request']['artifact_prefix'].endswith('/'+n['request_id']))
   self.assertEqual(env['negatives'][0]['request']['output_fixture']['bytes'],new['cases'][0]['request']['output_fixture']['bytes']+1)
   for n in ('prepare_guest_run_r6.py','al2023_output_fixture_runner_r6.py'):compile((out/n).read_bytes(),n,'exec')
   with self.assertRaises(ValueError):r.renew(root,elf,package,freeze,out)
if __name__=='__main__':unittest.main()
