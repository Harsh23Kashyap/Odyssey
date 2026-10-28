"""Check rejection of ambiguous archive service-checksum evidence."""
import base64
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('archive_upload', Path(__file__).with_name('upload_archives.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class IntegrityContract(unittest.TestCase):
    def setUp(self):
        self.row = {'archive_sha256': 'a1' * 32, 'archive_bytes': 1234}
        self.head = {'ChecksumSHA256': base64.b64encode(bytes.fromhex('a1' * 32)).decode(),
                     'ChecksumType': 'FULL_OBJECT', 'ContentLength': 1234}

    def test_full_object_match(self):
        module.verify_head(self.head, self.row)

    def test_composite_is_not_full_object(self):
        with self.assertRaises(ValueError):
            module.verify_head(dict(self.head, ChecksumType='COMPOSITE'), self.row)

    def test_user_metadata_is_not_service_checksum(self):
        with self.assertRaises(ValueError):
            module.verify_head({'ContentLength': 1234, 'Metadata': {'sha256': 'a1' * 32}}, self.row)

    def test_incorrect_bytes(self):
        with self.assertRaises(ValueError):
            module.verify_head(dict(self.head, ContentLength=1233), self.row)

    def test_incorrect_service_sha(self):
        with self.assertRaises(ValueError):
            module.verify_head(dict(self.head, ChecksumSHA256='wrong'), self.row)


if __name__ == '__main__':
    unittest.main()
