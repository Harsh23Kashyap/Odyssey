from pathlib import Path
import importlib.util,stat,tempfile,unittest,zipfile
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('package_candidate',Path(__file__).with_name('prepare_package.py'));p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
class Package(unittest.TestCase):
 def test_replace_worker_metadata_layer_and_deterministic_bytes_no_overwrite(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();(root/'evidence/fixture').mkdir(parents=True);main='evidence/fixture/main.zip';layer='evidence/fixture/layer.zip';elf='evidence/fixture/worker';new=b'\x7fELF-newfixture';(root/elf).write_bytes(new);(root/layer).write_bytes(b'exact-layer-byte-fixture')
   info=zipfile.ZipInfo('bootstrap',(2020,1,2,3,4,6));info.compress_type=zipfile.ZIP_DEFLATED;info.create_system=3;info.external_attr=(stat.S_IFREG|0o755)<<16;info.comment=b'original-member-comment'
   with zipfile.ZipFile(root/main,'w') as z:z.comment=b'original-archive-comment';z.writestr(info,b'originalworker')
   proof={'main_members':p.inspect_zip(root/main),'layer_members':[],'source_bundle_sha256':'a'*64}
   with patch.multiple(p,MAIN=main,LAYER=layer,ELF=elf,ELF_SHA=p.digest(new),ELF_BYTES=len(new),LAYER_SHA=p.sha(root/layer)),patch.object(p,'verify_inputs',return_value=proof):
    result=p.prepare(root,'evidence/build/output-role-package-r3/test-a');again=p.prepare(root,'evidence/build/output-role-package-r3/test-b')
    self.assertEqual(result['worker_package']['sha256'],again['worker_package']['sha256']);self.assertEqual((root/result['telemetry_layer']['path']).read_bytes(),(root/layer).read_bytes());self.assertEqual((root/elf).read_bytes(),new)
    with zipfile.ZipFile(root/result['worker_package']['path']) as z:self.assertEqual(z.read('bootstrap'),new);self.assertEqual(z.comment,b'original-archive-comment');self.assertEqual(p.metadata(z.getinfo('bootstrap')),proof['main_members'][0]['metadata'])
    before=(root/result['worker_package']['path']).read_bytes()
    with self.assertRaisesRegex(ValueError,'OUTPUT_EXISTS'):p.prepare(root,'evidence/build/output-role-package-r3/test-a')
    self.assertEqual((root/result['worker_package']['path']).read_bytes(),before)
 def test_active_or_nonchild_destination_rejected_before_input_reads(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve()
   for destination in ('src/new','python/new','evidence/gates/new','evidence/build/output-role-package-r3/a/b','../escape','/tmp/escape'):
    with self.subTest(destination=destination),patch.object(p,'verify_inputs',side_effect=AssertionError('must not read')):
     with self.assertRaisesRegex(ValueError,'OUTPUT_STAGING_SCOPE'):p.prepare(root,destination)
   self.assertEqual(list(root.iterdir()),[])
if __name__=='__main__':unittest.main()
