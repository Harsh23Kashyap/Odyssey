import hashlib, importlib.util, io, json, sys, tarfile, types, unittest
from pathlib import Path
from unittest.mock import patch

with patch.dict(sys.modules, {'boto3': types.ModuleType('boto3'),
    'botocore': types.ModuleType('botocore'),
    'botocore.config': types.SimpleNamespace(Config=object),
    'botocore.exceptions': types.SimpleNamespace(ClientError=Exception)}):
    spec = importlib.util.spec_from_file_location('preserve', Path(__file__).with_name('preserve.py'))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

class AuditTests(unittest.TestCase):
    def fixture(self, names=('one',), mode=0o644, expected_sha=None):
        output = io.BytesIO()
        with tarfile.open(fileobj=output, mode='w:gz') as archive:
            for name in names:
                info = tarfile.TarInfo(name); info.size = 3; info.mode = mode
                archive.addfile(info, io.BytesIO(b'abc'))
        row = {'archive_member':'one','bytes':3,'mode':0o644,
               'sha256': expected_sha or hashlib.sha256(b'abc').hexdigest()}
        return output.getvalue(), {'source_members':[row], 'control_members':[], 'source_rows_sha256':'rows'}
    def test_complete_full_body_and_members(self):
        raw, manifest = self.fixture(); body = m.ObservedBody(io.BytesIO(raw),len(raw))
        result = m.audit(body, manifest)
        self.assertEqual((result['member_count'],result['raw_bytes']), (1,3))
        self.assertEqual((body.count,body.hash.hexdigest()),(len(raw),hashlib.sha256(raw).hexdigest()))
    def test_duplicate_member_refused(self):
        raw, manifest = self.fixture(('one','one'))
        with self.assertRaisesRegex(ValueError,'UNEXPECTED_MEMBER'): m.audit(m.ObservedBody(io.BytesIO(raw),len(raw)),manifest)
    def test_missing_member_refused(self):
        raw, manifest = self.fixture(())
        with self.assertRaisesRegex(ValueError,'MISSING'): m.audit(m.ObservedBody(io.BytesIO(raw),len(raw)),manifest)
    def test_member_hash_refused(self):
        raw, manifest = self.fixture(expected_sha='0'*64)
        with self.assertRaisesRegex(ValueError,'HASH'): m.audit(m.ObservedBody(io.BytesIO(raw),len(raw)),manifest)
    def test_mode_refused(self):
        raw, manifest = self.fixture(mode=0o755)
        with self.assertRaisesRegex(ValueError,'METADATA'): m.audit(m.ObservedBody(io.BytesIO(raw),len(raw)),manifest)
    def test_body_limit_refused(self):
        with self.assertRaisesRegex(ValueError,'OVERSIZE'): m.ObservedBody(io.BytesIO(b'ab'),1).read(2)
    def test_complete_manifest_and_row_digest_refusal(self):
        def row(name):
            return {'path': name, 'archive_member': name, 'type':'file', 'mode':0o644,
                    'bytes':0,'sha256':hashlib.sha256(b'').hexdigest()}
        source = [row('source/'+str(i)) for i in range(45999)]
        controls = [row('__closure_control__/evidence/source/freeze.json'),row('__closure_control__/evidence/build/manifest.json')]
        members = sorted(source+controls,key=lambda r:r['archive_member'])
        digest = lambda rows: hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
        manifest = {'schema':'current-source-control-archive-manifest-v1','source_members':source,
            'control_members':controls,'members':members,'source_member_count':45999,
            'archive_member_count':46001,'raw_member_bytes':0,
            'source_rows_sha256':digest(source),'rows_sha256':digest(members)}
        m.validate_manifest(manifest)
        manifest['source_rows_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'SOURCE_ROWS_DIGEST'): m.validate_manifest(manifest)

if __name__ == '__main__': unittest.main()
