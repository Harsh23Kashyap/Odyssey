import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).with_name('build_numpy_closure.py')
spec = importlib.util.spec_from_file_location('numpy_closure_under_test', SOURCE)
builder = importlib.util.module_from_spec(spec)
exec(compile(SOURCE.read_bytes(), str(SOURCE), 'exec'), builder.__dict__)


class NumpyClosureTests(unittest.TestCase):
    def test_resolved_symlink_bytes_and_link_provenance_both_enter_inventory(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            physical = root / 'Cellar/numpy/2.4.4/pkg/value.py'
            physical.parent.mkdir(parents=True)
            physical.write_bytes(b'actual-numpy-module\n')
            logical = root / 'lib/python3.14/site-packages/numpy'
            logical.mkdir(parents=True)
            (logical / 'value.py').symlink_to(os.path.relpath(physical, logical))
            # The fixture lives under the system temporary directory, so widen
            # only this in-memory test's trusted root to `/`; production keeps
            # the fixed /opt/homebrew boundary.
            with patch.object(builder, 'HOME_BREW', Path('/')):
                inventory = builder.Inventory()
                inventory.add_tree(logical, 'opt/homebrew/lib/python3.14/site-packages/numpy')
            link = inventory.members['opt/homebrew/lib/python3.14/site-packages/numpy/value.py']
            physical_key = physical.resolve().relative_to(Path('/')).as_posix()
            target = inventory.members[physical_key]
            self.assertEqual(link['type'], 'symlink')
            self.assertEqual(target['type'], 'file')
            self.assertEqual(target['sha256'], hashlib.sha256(b'actual-numpy-module\n').hexdigest())
            self.assertEqual(link['resolved_source_path'], str(physical.resolve()))

    def test_archive_bytes_are_deterministic_and_body_hashes_are_rechecked(self):
        body = b'package bytes'
        members = {
            'numpy': {'path':'numpy','type':'directory','bytes':0,'mode':0o755,'source_path':'/fixture/numpy','_data':None},
            'numpy/value.py': {'path':'numpy/value.py','type':'file','bytes':len(body),
                'sha256':hashlib.sha256(body).hexdigest(),'mode':0o644,'source_path':'/fixture/numpy/value.py','_data':body},
            'numpy/link.py': {'path':'numpy/link.py','type':'symlink','bytes':0,'mode':0o777,
                'source_path':'/fixture/numpy/link.py','link_target':'value.py','resolved_source_path':'/fixture/numpy/value.py','_data':None},
        }
        manifest = builder.canonical({'schema':'fixture-v1','members':[
            {k:v for k,v in row.items() if k!='_data'} for row in members.values()]})
        with tempfile.TemporaryDirectory() as td:
            a, b = Path(td)/'a.tar.gz', Path(td)/'b.tar.gz'
            for path in (a,b):
                with path.open('wb') as stream: builder.write_deterministic_archive(stream,list(members.values()),manifest)
            self.assertEqual(a.read_bytes(),b.read_bytes())
            counted_bytes, counted_sha = builder.count_deterministic_archive(list(members.values()), manifest)
            self.assertEqual(counted_bytes, a.stat().st_size)
            self.assertEqual(counted_sha, hashlib.sha256(a.read_bytes()).hexdigest())
            self.assertEqual(builder.required_headroom_bytes(counted_bytes, len(manifest)),
                             builder.FREE_FLOOR + builder.FREE_MARGIN + counted_bytes + len(manifest) + builder.MAX_DESCRIPTOR_BYTES)
            builder.verify_archive(a,members,manifest)
            corrupt = {k:dict(v) for k,v in members.items()}
            corrupt['numpy/value.py']['_data'] = b'changed bytes'
            bad = Path(td)/'bad.tar.gz'
            with bad.open('wb') as stream: builder.write_deterministic_archive(stream,list(corrupt.values()),manifest)
            with self.assertRaisesRegex(ValueError,'ARCHIVE_FILE_HASH_DRIFT'):
                builder.verify_archive(bad,corrupt,manifest)

    def test_dependency_basename_allowlist_is_fail_closed(self):
        self.assertIn('libopenblas.0.dylib', builder.ALLOWED_NON_SYSTEM_DYLIBS)
        self.assertNotIn('libunexpected.dylib', builder.ALLOWED_NON_SYSTEM_DYLIBS)
        self.assertEqual(builder.MAX_RAW_BYTES,128*1024*1024)


if __name__ == '__main__':
    unittest.main()
