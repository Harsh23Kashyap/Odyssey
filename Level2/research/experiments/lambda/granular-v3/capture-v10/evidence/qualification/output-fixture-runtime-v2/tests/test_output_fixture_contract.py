import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent
SOURCE = HERE.parent / 'sources/candidate/python/output_fixture_contract.py'
spec = importlib.util.spec_from_file_location('output_fixture_contract_candidate', SOURCE)
contract = importlib.util.module_from_spec(spec)
spec.loader.exec_module(contract)


def sha(b):
    return hashlib.sha256(b).hexdigest()


class OutputFixtureCatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        publisher = self.root / contract.PUBLISHER_RELATIVE
        publisher.parent.mkdir(parents=True)
        shutil.copyfile(PACKAGE.parent / 'fixture-archive-publisher-v2/publish_fixtures.py', publisher)
        self.manifest_path = self.root / contract.MANIFEST_RELATIVE
        self.manifest_path.parent.mkdir(parents=True)
        (self.root / 'config').mkdir(parents=True)
        (self.root / 'config/campaign.json').write_text(json.dumps({'aws':{'artifact_prefix':'capture/base'}}))
        schema = [
            {'name': 'l_orderkey', 'family': 'integer'},
            {'name': 'l_linenumber', 'family': 'integer'},
            {'name': 'l_quantity', 'family': 'decimal'},
            {'name': 'l_extendedprice', 'family': 'decimal'},
            {'name': 'l_shipdate', 'family': 'date'},
        ]
        logical = {
            'algorithm': 'v3-typed-row-v1', 'rows': 1000,
            'schema': schema,
            'sum_sha256_mod_2_256': '1' * 64, 'second_sum_sha256_mod_2_256': '2' * 64,
            'ordered_sha256': '3' * 64, 'sorted_row_hashes_sha256': '4' * 64,
            'validation_strength': 'PROBABILISTIC_FULL_ROW_MULTIPLICITY_SCREENING',
        }
        self.fixture = {
            'identity': 'W1000', 'row_count': 1000, 'format': 'arrow_ipc_file',
            'artifact_bytes': 1234, 'artifact_sha256': '5' * 64,
            'schema': logical['schema'], 'logical_digest': logical,
            'logical_digest_sha256': sha((json.dumps(logical, sort_keys=True, separators=(',', ':'), ensure_ascii=False) + '\n').encode()),
            'sql_sha256': '6' * 64, 'reference_sha256': '7' * 64,
            'native_types': ['BIGINT', 'INTEGER', 'DECIMAL(15,2)', 'DECIMAL(15,2)', 'DATE'],
        }
        self.data_sha = '8' * 64
        self.workload_sha = '9' * 64
        manifest = {'schema_version': 1, 'status': 'OFFLINE_FIXTURES_CREATED_AND_VERIFIED',
                    'source_pins': {'dataset_manifest_sha256': self.data_sha,
                                    'workload_catalog_sha256': self.workload_sha},
                    'fixtures': [self.fixture]}
        self.manifest_path.write_text(json.dumps(manifest))
        self.receipt_path = self.root / 'evidence/archive/W1000.json'
        self.receipt_path.parent.mkdir(parents=True)
        content_key = 'capture/base/output-fixtures/sha256/' + self.fixture['artifact_sha256']
        config_sha = sha((self.root / 'config/campaign.json').read_bytes())
        receipt = {'status': contract.FIXTURE_STATUS, 'bucket': 'capture', 'key': content_key,
                   'version_id': 'v-immutable-1', 'storage_identity_mode':'VERSION_PINNED',
                   'version_state':'VERSIONED', 'etag':'etag-v1', 'bytes': 1234, 'sha256': '5' * 64,
                   'http_status':200,'complete_get':True,'publication_precondition':'IfNoneMatch:*',
                   'conditional_put_outcome':'ACKNOWLEDGED','put_error':None,
                   'manifest_sha256':sha(self.manifest_path.read_bytes()),
                   'publisher_sha256':sha(publisher.read_bytes()),'configuration_sha256':config_sha,'mutation_limit':None}
        self.receipt_path.write_text(json.dumps(receipt))
        entry = dict(self.fixture, dataset_manifest_sha256=self.data_sha,
                     workload_catalog_sha256=self.workload_sha, bucket='capture',
                     key=content_key, version_id='v-immutable-1',
                     storage_identity_mode='VERSION_PINNED', version_state='VERSIONED', etag='etag-v1',
                     archive_receipt_path='evidence/archive/W1000.json',
                     archive_receipt_sha256=sha(self.receipt_path.read_bytes()))
        self.catalog = {
            'schema_version': 1, 'status': contract.ARCHIVE_STATUS,
            'manifest_path': contract.MANIFEST_RELATIVE,
            'manifest_sha256': sha(self.manifest_path.read_bytes()),
            'source_pins': {'dataset_manifest_sha256': self.data_sha,
                            'workload_catalog_sha256': self.workload_sha},
            'fixtures': [entry],
        }
        catalog_path = self.root / contract.CATALOG_RELATIVE
        catalog_path.parent.mkdir(parents=True, exist_ok=True)
        catalog_path.write_text(json.dumps(self.catalog))
        self.cell = {'row_count': 1000}

    def tearDown(self):
        self.tmp.cleanup()

    def descriptor(self):
        return contract.descriptor_for(self.root, 'capture', self.cell, '6' * 64,
                                       self.data_sha, self.workload_sha, '7' * 64)

    def test_verified_catalog_creates_exact_archived_object_descriptor(self):
        d = self.descriptor()
        self.assertEqual((d['key'], d['version_id'], d['bytes'], d['sha256']),
                         (self.catalog['fixtures'][0]['key'], 'v-immutable-1', 1234, '5' * 64))
        self.assertEqual(d['logical_digest'], self.fixture['logical_digest'])

    def test_pending_archive_status_rejected(self):
        self.catalog['status'] = 'NOT_ARCHIVED'
        (self.root / contract.CATALOG_RELATIVE).write_text(json.dumps(self.catalog))
        with self.assertRaisesRegex(ValueError, 'ARCHIVE_NOT_READY'):
            self.descriptor()

    def test_source_sha_change_rejected(self):
        self.catalog['source_pins']['workload_catalog_sha256'] = 'a' * 64
        (self.root / contract.CATALOG_RELATIVE).write_text(json.dumps(self.catalog))
        with self.assertRaisesRegex(ValueError, 'SOURCE_IDENTITY_MISMATCH'):
            self.descriptor()

    def test_archive_receipt_tamper_rejected(self):
        self.receipt_path.write_text('{"status":"FULL_OBJECT_GET_SHA256_MATCH"}')
        with self.assertRaisesRegex(ValueError, 'ARCHIVE_RECEIPT_HASH'):
            self.descriptor()

    def test_ack_receipt_requires_null_put_error(self):
        receipt = json.loads(self.receipt_path.read_text())
        receipt['put_error'] = {'error_class':'ReadTimeoutError','error_code':None,'http_status':None}
        self.receipt_path.write_text(json.dumps(receipt))
        self.catalog['fixtures'][0]['archive_receipt_sha256'] = sha(self.receipt_path.read_bytes())
        (self.root / contract.CATALOG_RELATIVE).write_text(json.dumps(self.catalog))
        with self.assertRaisesRegex(ValueError, 'ARCHIVE_RECEIPT_MISMATCH'):
            self.descriptor()

    def test_schema_or_digest_change_rejected(self):
        self.catalog['fixtures'][0]['logical_digest']['rows'] = 999
        (self.root / contract.CATALOG_RELATIVE).write_text(json.dumps(self.catalog))
        with self.assertRaisesRegex(ValueError, 'MANIFEST_ENTRY_MISMATCH:logical_digest'):
            self.descriptor()

    def test_sql_or_reference_identity_change_rejected(self):
        with self.assertRaisesRegex(ValueError, 'SQL_REFERENCE_OR_CELL_MISMATCH'):
            contract.descriptor_for(self.root, 'capture', self.cell, 'a' * 64,
                                    self.data_sha, self.workload_sha, '7' * 64)

    def test_duplicate_fixture_identity_rejected(self):
        self.catalog['fixtures'].append(dict(self.catalog['fixtures'][0]))
        (self.root / contract.CATALOG_RELATIVE).write_text(json.dumps(self.catalog))
        with self.assertRaisesRegex(ValueError, 'IDENTITY_COVERAGE'):
            self.descriptor()

    def test_missing_archive_object_field_rejected(self):
        self.catalog['fixtures'][0].pop('version_id')
        (self.root / contract.CATALOG_RELATIVE).write_text(json.dumps(self.catalog))
        with self.assertRaisesRegex(ValueError, 'ARCHIVE_ENTRY_FIELDS'):
            self.descriptor()

    def test_object_version_mismatch_rejected(self):
        receipt = json.loads(self.receipt_path.read_bytes())
        receipt['version_id'] = 'another-version'
        self.receipt_path.write_text(json.dumps(receipt))
        self.catalog['fixtures'][0]['archive_receipt_sha256'] = sha(self.receipt_path.read_bytes())
        (self.root / contract.CATALOG_RELATIVE).write_text(json.dumps(self.catalog))
        with self.assertRaisesRegex(ValueError, 'ARCHIVE_RECEIPT_MISMATCH'):
            self.descriptor()

    def test_null_object_version_rejected_as_mutable(self):
        self.catalog['fixtures'][0]['version_id'] = 'null'
        self.catalog['fixtures'][0]['storage_identity_mode'] = 'VERSION_PINNED'
        self.catalog['fixtures'][0]['version_state'] = 'VERSIONED'
        receipt = json.loads(self.receipt_path.read_bytes())
        receipt['version_id'] = 'null'
        self.receipt_path.write_text(json.dumps(receipt))
        self.catalog['fixtures'][0]['archive_receipt_sha256'] = sha(self.receipt_path.read_bytes())
        (self.root / contract.CATALOG_RELATIVE).write_text(json.dumps(self.catalog))
        with self.assertRaisesRegex(ValueError, 'ARCHIVE_OBJECT_IDENTITY'):
            self.descriptor()


    def test_explicit_content_addressed_unversioned_object_is_admitted_with_etag(self):
        sha256 = self.fixture['artifact_sha256']
        key = 'capture/base/output-fixtures/sha256/' + sha256
        self.catalog['fixtures'][0].update(key=key, version_id=None,
            storage_identity_mode='UNVERSIONED_CONTENT_ADDRESSED', version_state='UNVERSIONED', etag='etag-unversioned')
        receipt = json.loads(self.receipt_path.read_bytes())
        receipt.update(key=key, version_id=None, storage_identity_mode='UNVERSIONED_CONTENT_ADDRESSED',
                       version_state='UNVERSIONED', etag='etag-unversioned',
                       mutation_limit='Replacement remains technically possible; every fetch requires IfMatch and complete byte SHA256/length validation.')
        self.receipt_path.write_text(json.dumps(receipt))
        self.catalog['fixtures'][0]['archive_receipt_sha256'] = sha(self.receipt_path.read_bytes())
        (self.root / contract.CATALOG_RELATIVE).write_text(json.dumps(self.catalog))
        descriptor = self.descriptor()
        self.assertEqual(descriptor['storage_identity_mode'], 'UNVERSIONED_CONTENT_ADDRESSED')
        self.assertIsNone(descriptor['version_id'])
        self.assertEqual(descriptor['etag'], 'etag-unversioned')

    def test_wrong_requested_row_count_rejected(self):
        self.cell['row_count'] = 10000
        with self.assertRaisesRegex(ValueError, 'IDENTITY_COVERAGE'):
            self.descriptor()

    def test_native_type_mismatch_rejected(self):
        self.catalog['fixtures'][0]['native_types'][0] = 'INTEGER'
        (self.root / contract.CATALOG_RELATIVE).write_text(json.dumps(self.catalog))
        with self.assertRaisesRegex(ValueError, 'MANIFEST_ENTRY_MISMATCH:native_types'):
            self.descriptor()

    def test_symlinked_manifest_is_rejected(self):
        original = self.manifest_path.read_bytes()
        self.manifest_path.unlink()
        outside = self.root / 'outside.json'
        outside.write_bytes(original)
        self.manifest_path.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, 'OUTPUT_FIXTURE_SYMLINK'):
            self.descriptor()

    def test_catalog_path_traversal_is_rejected(self):
        self.catalog['fixtures'][0]['archive_receipt_path'] = '../outside.json'
        (self.root / contract.CATALOG_RELATIVE).write_text(json.dumps(self.catalog))
        with self.assertRaisesRegex(ValueError, 'OUTPUT_FIXTURE_PATH_SCOPE'):
            self.descriptor()

    def test_actual_prepared_artifacts_match_r3_manifest_pins(self):
        manifest_path = PACKAGE.parent / 'output-fixture-preparation-v1/actual-fixtures-r3/manifest.json'
        manifest = json.loads(manifest_path.read_bytes())
        for entry in manifest['fixtures']:
            artifact = PACKAGE / 'sources/candidate/testdata/output-fixture' / f"{entry['identity']}.arrow"
            contents = artifact.read_bytes()
            self.assertEqual(len(contents), entry['artifact_bytes'])
            self.assertEqual(sha(contents), entry['artifact_sha256'])
            self.assertEqual(entry['format'], 'arrow_ipc_file')
            self.assertEqual(entry['logical_digest']['rows'], entry['row_count'])
            self.assertEqual(entry['logical_digest']['schema'], entry['schema'])


if __name__ == '__main__':
    unittest.main()
