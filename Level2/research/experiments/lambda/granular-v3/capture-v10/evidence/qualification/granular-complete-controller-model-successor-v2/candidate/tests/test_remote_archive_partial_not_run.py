"""Regression coverage for the one typed partial-audit cache state.

Uses a copied, non-reserve readiness fixture from Q3 attempt 5d194823; tests do
not read or mutate the live archive tree or make S3 calls.
"""
from __future__ import annotations
import hashlib
import importlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
def find_capture_root():
    for candidate in HERE.parents:
        if (candidate / 'Cargo.toml').is_file() and (candidate / 'python' / 'remote_archive.py').is_file() and (candidate / 'evidence' / 'remote-cache').is_dir():
            return candidate
    raise RuntimeError('CAPTURE_ROOT_NOT_FOUND')

SOURCE_ROOT = find_capture_root()
STAGED_PYTHON = HERE.parents[1] / 'python'
sys.path.insert(0, str(STAGED_PYTHON))
sys.path.insert(1, str(SOURCE_ROOT / 'python'))
cache = importlib.import_module('remote_archive')
assert Path(cache.__file__).resolve() == (STAGED_PYTHON / 'remote_archive.py').resolve()
ATTEMPT = '5d194823-9474-4143-89a7-26ce06b2f57a'
BASE = f'evidence/attempts/readiness/Q3-sf10-m10240-n2/{ATTEMPT}'
MANIFEST = f'evidence/remote-cache/attempts/{ATTEMPT}/manifest.json'


def read_json(path):
    return json.loads(Path(path).read_text())


def write_json(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, sort_keys=True, separators=(',', ':')) + '\n')


def entry(root, rel):
    path = root / rel
    return {'path': rel, 'bytes': path.stat().st_size, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


class PartialNotRunCacheTests(unittest.TestCase):
    def fixture(self):
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name).resolve()
        original = read_json(SOURCE_ROOT / MANIFEST)
        # Copy only evidence referenced by this one non-reserve attempt.
        paths = {MANIFEST, original['ledger_path'], original['request']['path'],
                 original['artifact_index']['path'], original['trace_audit']['path'],
                 original['approval']['path'], original['remote_auditor_receipt']['path']}
        index = read_json(SOURCE_ROOT / original['artifact_index']['path'])
        paths.add(index['trace_auditor_receipt']['path'])
        for rel in paths:
            destination = root / rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE_ROOT / rel, destination)
        # Keep the historical manifest bytes and registry pointer exact.
        registry_source = SOURCE_ROOT / 'evidence/remote-cache/registry.jsonl'
        pointer = next(json.loads(line) for line in registry_source.read_text().splitlines()
                       if json.loads(line)['path'] == MANIFEST)
        reg = root / 'evidence/remote-cache/registry.jsonl'
        reg.parent.mkdir(parents=True, exist_ok=True)
        reg.write_text(json.dumps(pointer, sort_keys=True, separators=(',', ':')) + '\n')
        return tmp, root, original

    def resign(self, root, record):
        # Rebind only the isolated test fixture after deliberate corruption.
        for field in ('request', 'artifact_index', 'trace_audit'):
            record[field] = entry(root, record[field]['path'])
        receipt = record.get('remote_auditor_receipt')
        if receipt:
            record['remote_auditor_receipt'] = entry(root, receipt['path'])
        manifest_path = root / MANIFEST
        write_json(manifest_path, record)
        pointer = entry(root, MANIFEST)
        (root / 'evidence/remote-cache/registry.jsonl').write_text(
            json.dumps(pointer, sort_keys=True, separators=(',', ':')) + '\n')

    def test_actual_partial_q3_proofs_remain_exported_and_are_not_eligible(self):
        tmp, root, original = self.fixture()
        with tmp:
            manifests = cache._manifests(root)
            self.assertEqual(len(manifests), 1)
            pointer, record = manifests[0]
            self.assertTrue(record['_derived_partial_not_run'])
            self.assertEqual(record['status'], 'REMOTE_ONLY_TRACE_BYTES_VERIFIED')
            self.assertEqual(len(record['remote_only_objects']), 112)
            # The settled trace index has 148 chunks; 112 raw full-GET proofs
            # remain available as known-incomplete evidence.
            ledger = (root / record['ledger_path']).read_bytes()
            binding = record['outcome_record']
            outcome = json.loads(ledger[binding['offset']:binding['offset'] + binding['bytes']])
            self.assertEqual(len(outcome['observation']['trace_index']['chunks']), 148)
            self.assertTrue(outcome['qualification']['query_correct'])
            self.assertFalse(outcome['qualification']['benchmark_eligible'])
            self.assertEqual(len(cache.raw_remote_objects(root)), 112)
            self.assertEqual((root / MANIFEST).read_bytes(), (SOURCE_ROOT / MANIFEST).read_bytes())
            copied_pointer = json.loads((root / 'evidence/remote-cache/registry.jsonl').read_text())
            source_pointer = next(json.loads(line) for line in
                                  (SOURCE_ROOT / 'evidence/remote-cache/registry.jsonl').read_text().splitlines()
                                  if json.loads(line)['path'] == MANIFEST)
            self.assertEqual(copied_pointer, source_pointer)

    def test_malformed_remote_chunk_key_is_not_partial_cache_authority(self):
        tmp, root, _ = self.fixture()
        with tmp:
            record = read_json(root / MANIFEST)
            index_path = root / record['artifact_index']['path']
            index = read_json(index_path)
            row = index['remote_only_trace_objects'][0]
            wrong = dict(row['remote_verification'], key='campaigns/foreign/trace/chunk-00000000.gtrace')
            row['source']['key'] = wrong['key']
            row['remote_verification'] = wrong
            record['remote_only_objects'][0] = wrong
            write_json(index_path, index)
            self.resign(root, record)
            with self.assertRaisesRegex(ValueError, 'CACHE_REMOTE_ONLY_BYTE_PROOF_INCOMPLETE'):
                cache._manifests(root)

    def test_malformed_hash_or_size_is_not_partial_cache_authority(self):
        for field, value in (('sha256', '0' * 64), ('bytes', 1)):
            with self.subTest(field=field):
                tmp, root, _ = self.fixture()
                with tmp:
                    record = read_json(root / MANIFEST)
                    index_path = root / record['artifact_index']['path']
                    index = read_json(index_path)
                    proof = dict(index['remote_only_trace_objects'][0]['remote_verification'])
                    proof[field] = value
                    index['remote_only_trace_objects'][0]['remote_verification'] = proof
                    record['remote_only_objects'][0] = proof
                    write_json(index_path, index)
                    self.resign(root, record)
                    with self.assertRaisesRegex(ValueError, 'CACHE_REMOTE_ONLY_BYTE_PROOF_INCOMPLETE'):
                        cache._manifests(root)

    def test_ineligible_query_predicate_is_required_for_partial_classification(self):
        tmp, root, _ = self.fixture()
        with tmp:
            record = read_json(root / MANIFEST)
            ledger_path = root / record['ledger_path']
            ledger = ledger_path.read_bytes()
            bound = record['outcome_record']
            start = bound['offset']
            end = start + bound['bytes']
            outcome = json.loads(ledger[start:end])
            outcome['qualification']['benchmark_eligible'] = True
            replacement = json.dumps(outcome, sort_keys=True, separators=(',', ':')).encode()
            ledger_path.write_bytes(ledger[:start] + replacement + b'\n' + ledger[end + 1:])
            record['outcome_record'] = {'offset': start, 'bytes': len(replacement),
                                        'sha256': hashlib.sha256(replacement).hexdigest()}
            self.resign(root, record)
            with self.assertRaisesRegex(ValueError, 'CACHE_REMOTE_ONLY_BYTE_PROOF_INCOMPLETE'):
                cache._manifests(root)

    def test_other_incomplete_trace_status_remains_fail_closed(self):
        tmp, root, _ = self.fixture()
        with tmp:
            record = read_json(root / MANIFEST)
            audit_path = root / record['trace_audit']['path']
            audit = read_json(audit_path)
            audit['errors'] = ['TRACE_IDENTITY_MISMATCH']
            write_json(audit_path, audit)
            self.resign(root, record)
            with self.assertRaisesRegex(ValueError, 'CACHE_REMOTE_ONLY_BYTE_PROOF_INCOMPLETE'):
                cache._manifests(root)

    def test_partial_local_rows_are_pinned_against_eviction(self):
        tmp, root, _ = self.fixture()
        with tmp:
            pointer, record = cache._manifests(root)[0]
            record['_derived_partial_not_run'] = True
            with self.assertRaisesRegex(cache.CacheHoldError, 'CACHE_PARTIAL_TRACE_REPRESENTATIONS_PINNED'):
                cache._evict(root, pointer, record)


if __name__ == '__main__':
    unittest.main()
