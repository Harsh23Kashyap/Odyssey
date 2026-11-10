"""Hermetic tests for exact supplemental public-Q archive closure."""
import ast
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import campaign
from archive import create_manifest, verify_manifest


def sha_bytes(raw):
    return hashlib.sha256(raw).hexdigest()


def write_index(root, artifacts):
    path = Path(root) / campaign.SUPPLEMENTAL_PUBLIC_Q_INDEX
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'schema_version': 1,
                                'kind': campaign.SUPPLEMENTAL_PUBLIC_Q_INDEX_KIND,
                                'artifacts': artifacts}, sort_keys=True) + '\n')
    return path


def row(root, relative):
    raw = (Path(root) / relative).read_bytes()
    return {'path': relative, 'bytes': len(raw), 'sha256': sha_bytes(raw)}


def close_branch(tree):
    dispatch = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'dispatch')
    return next(n for n in ast.walk(dispatch) if isinstance(n, ast.If)
                and ast.unparse(n.test) == "command == 'close'")


class SupplementalArchiveIndexTests(unittest.TestCase):
    def test_exact_allowlist_included_and_unlisted_q_omitted(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            listed = ['Q/decision/review.json', 'Q/summary/verification.json']
            for rel, payload in zip(listed, (b'review-body', b'verification-body')):
                path = root / rel; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(payload)
            unlisted = root / 'Q/draft/unreviewed.json'; unlisted.parent.mkdir(parents=True); unlisted.write_bytes(b'draft')
            refs = [row(root, rel) for rel in listed]
            index = write_index(root, refs)
            index_path, index_ref, loaded = campaign._load_supplemental_public_q_index(root)
            self.assertEqual(index_path, index.resolve())
            self.assertEqual(loaded, refs)
            closure = root / 'evidence/closure/index.json'; closure.parent.mkdir(parents=True)
            qualification = root / 'evidence/qualification'
            create_manifest(root, [qualification, *campaign._supplemental_public_q_paths(root, loaded)], closure)
            verify_manifest(root, closure)
            campaign._verify_supplemental_public_q_manifest(closure, index_ref, loaded)
            manifest = json.loads(closure.read_text())
            paths = {item['path'] for item in manifest['files']}
            self.assertIn(campaign.SUPPLEMENTAL_PUBLIC_Q_INDEX, paths)
            self.assertTrue(set(listed).issubset(paths))
            self.assertNotIn('Q/draft/unreviewed.json', paths)

    def test_index_and_artifact_missing_or_changed_are_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaisesRegex(ValueError, 'SUPPLEMENTAL_Q_INDEX_MISSING'):
                campaign._load_supplemental_public_q_index(root)
            path = root / 'Q/proof.json'; path.parent.mkdir(parents=True); path.write_bytes(b'proof')
            ref = row(root, 'Q/proof.json'); write_index(root, [ref])
            index_path, index_ref, rows = campaign._load_supplemental_public_q_index(root)
            args = type('Args', (), {'command': 'close', '_supplemental_q_index_sha256': '0' * 64})()
            with patch.object(campaign, 'require_gate'):
                with self.assertRaisesRegex(ValueError, 'CHANGED_AFTER_ACTION_START'):
                    campaign.dispatch(args, root, {'blocks': []}, root)
            path.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'IDENTITY_MISMATCH'):
                campaign._load_supplemental_public_q_index(root)
            self.assertNotEqual(index_ref['sha256'], sha_bytes(path.read_bytes()))

    def test_single_explicit_archive_over_64mib_is_stream_verified_and_allowed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); path = root/'Q/archive/runtime99.tar.gz'
            path.parent.mkdir(parents=True)
            size = 64 * 1024 * 1024 + 17
            with path.open('wb') as stream:
                stream.truncate(size)
            digest = campaign.digest(path)
            refs = [{'path': 'Q/archive/runtime99.tar.gz', 'bytes': size, 'sha256': digest}]
            write_index(root, refs)
            _, _, loaded = campaign._load_supplemental_public_q_index(root)
            self.assertEqual(loaded, refs)
            self.assertGreater(loaded[0]['bytes'], 64 * 1024 * 1024)
            self.assertEqual(campaign.SUPPLEMENTAL_PUBLIC_Q_MAX_BYTES, 64 * 1024 * 1024 * 1024)

    def test_control_plane_limits_and_bool_schema_version_are_enforced(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); q = root/'Q'; q.mkdir()
            for name in ('a.json', 'b.json'):
                (q/name).write_bytes(b'x')
            refs = [row(root, 'Q/a.json'), row(root, 'Q/b.json')]
            write_index(root, refs)
            with patch.object(campaign, 'SUPPLEMENTAL_PUBLIC_Q_MAX_ENTRIES', 1):
                with self.assertRaisesRegex(ValueError, 'SUPPLEMENTAL_Q_INDEX_SCHEMA_INVALID'):
                    campaign._load_supplemental_public_q_index(root)
            with patch.object(campaign, 'SUPPLEMENTAL_PUBLIC_Q_MAX_BYTES', 1):
                with self.assertRaisesRegex(ValueError, 'SUPPLEMENTAL_Q_TOTAL_BYTES_LIMIT'):
                    campaign._load_supplemental_public_q_index(root)
            with patch.object(campaign, 'SUPPLEMENTAL_PUBLIC_Q_MAX_INDEX_BYTES', 8):
                with self.assertRaisesRegex(ValueError, 'SUPPLEMENTAL_Q_INDEX_MISSING_OR_OVERSIZED'):
                    campaign._load_supplemental_public_q_index(root)
            bad = root/campaign.SUPPLEMENTAL_PUBLIC_Q_INDEX
            bad.write_text(json.dumps({'schema_version': True,
                                       'kind': campaign.SUPPLEMENTAL_PUBLIC_Q_INDEX_KIND,
                                       'artifacts': []}) + '\n')
            with self.assertRaisesRegex(ValueError, 'SUPPLEMENTAL_Q_INDEX_SCHEMA_INVALID'):
                campaign._load_supplemental_public_q_index(root)

    def test_traversal_glob_q_root_and_sealed_names_are_refused(self):
        for bad in ('Q/../outside.json', 'Q/*.json', 'Q', 'Q/sealed-reserve/private.json'):
            with self.subTest(path=bad), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                target = root / 'Q/example.json'; target.parent.mkdir(parents=True); target.write_bytes(b'x')
                write_index(root, [{'path': bad, 'bytes': 1, 'sha256': sha_bytes(b'x')}])
                with self.assertRaisesRegex(ValueError, 'SUPPLEMENTAL_Q_PATH_INVALID'):
                    campaign._load_supplemental_public_q_index(root)

    def test_missing_file_directory_symlink_and_unsorted_duplicate_rows_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); q = root / 'Q'; q.mkdir(); (q/'dir').mkdir()
            (q/'a.json').write_bytes(b'a')
            for rel in ('Q/missing.json', 'Q/dir'):
                write_index(root, [{'path': rel, 'bytes': 1, 'sha256': sha_bytes(b'a')}])
                with self.assertRaisesRegex(ValueError, 'SUPPLEMENTAL_Q_(FILE_MISSING|NOT_REGULAR_FILE)'):
                    campaign._load_supplemental_public_q_index(root)
            link = q/'link.json'
            try:
                link.symlink_to(q/'a.json')
            except OSError:
                self.skipTest('symlink creation unavailable')
            write_index(root, [{'path': 'Q/link.json', 'bytes': 1, 'sha256': sha_bytes(b'a')}])
            with self.assertRaisesRegex(ValueError, 'SUPPLEMENTAL_Q_PATH_SYMLINK'):
                campaign._load_supplemental_public_q_index(root)
            refs = [row(root, 'Q/a.json'), row(root, 'Q/a.json')]
            write_index(root, refs)
            with self.assertRaisesRegex(ValueError, 'SUPPLEMENTAL_Q_DUPLICATE_PATH'):
                campaign._load_supplemental_public_q_index(root)

    def test_manifest_missing_or_changed_listed_row_is_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); p = root/'Q/a.json'; p.parent.mkdir(parents=True); p.write_bytes(b'body')
            refs = [row(root, 'Q/a.json')]; index_path = write_index(root, refs)
            _, index_ref, loaded = campaign._load_supplemental_public_q_index(root)
            manifest = root/'evidence/closure/index.json'; manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({'files': [{'path': index_ref['path'], 'bytes': index_ref['bytes'], 'sha256': index_ref['sha256']}]}))
            with self.assertRaisesRegex(ValueError, 'MANIFEST_BINDING_MISMATCH:Q/a.json'):
                campaign._verify_supplemental_public_q_manifest(manifest, index_ref, loaded)

    def test_close_keeps_original_gate_reserve_skip_and_remote_closure_contract(self):
        baseline = Path(campaign.ROOT)/'evidence/source/objects/3e65a33fa6f0d8795ae8c1909d1ae5764afbf10bd3c1061edb3b671f59a9ba7a'
        self.assertTrue(baseline.is_file())
        old_tree = ast.parse(baseline.read_bytes())
        current_tree = ast.parse(Path(campaign.__file__).read_bytes())
        old_close, current_close = close_branch(old_tree), close_branch(current_tree)
        def loop_for_target(node, target):
            return next(n for n in node.body if isinstance(n, ast.For) and ast.unparse(n.target) == target)
        self.assertEqual(ast.dump(loop_for_target(old_close, 'gate'), include_attributes=False),
                         ast.dump(loop_for_target(current_close, 'gate'), include_attributes=False))
        self.assertEqual(ast.dump(loop_for_target(old_close, 'block'), include_attributes=False),
                         ast.dump(loop_for_target(current_close, 'block'), include_attributes=False))
        source = ast.unparse(current_close)
        self.assertIn("if block == 'reserve':", source)
        self.assertIn('integrity_only=True', source)
        self.assertIn('external_references(root, integrity_only=True)', source)
        self.assertIn('raw_remote_objects(root, integrity_only=True)', source)
        self.assertIn("'artifact_paths': [output, index_path]", source)
        self.assertNotIn("root / 'evidence/sealed-reserve'", ast.unparse(_fn(current_tree, '_load_supplemental_public_q_index')))

    def test_close_action_binds_index_as_input_and_output(self):
        current_tree = ast.parse(Path(campaign.__file__).read_bytes())
        main = _fn(current_tree, 'main')
        source = ast.unparse(main)
        self.assertIn("if args.command == 'close':", source)
        self.assertIn('args._supplemental_q_index_sha256 = supplemental_index_ref[\'sha256\']', source)
        self.assertIn('action_inputs.append(supplemental_index_path)', source)
        close_source = ast.unparse(close_branch(current_tree))
        self.assertIn("'artifact_paths': [output, index_path]", close_source)


def _fn(tree, name):
    return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)


if __name__ == '__main__':
    unittest.main()
