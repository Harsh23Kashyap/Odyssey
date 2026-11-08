from pathlib import Path
import shutil
cap=Path(__file__).resolve().parents[1]
src=cap/'tests'
out=cap/'Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v7/staged/tests'
out.mkdir(parents=True,exist_ok=False)
# Campaign close test must bind the explicit empty supplemental index used by this isolated fixture.
p=src/'test_campaign.py'; s=p.read_text()
old="""            cfg = {'blocks': {}, 'documentation': {'canonical_journal': '../ENGINEERING-JOURNAL.md'}}
            with patch('campaign.require_gate'), patch('campaign.create_manifest') as create, patch('campaign.verify_manifest'):
                dispatch(SimpleNamespace(command='close'), root, cfg, root / 'action')
"""
new="""            cfg = {'blocks': {}, 'documentation': {'canonical_journal': '../ENGINEERING-JOURNAL.md'}}
            index = root / 'evidence/qualification/supplemental-archive-index-v1.json'
            index.parent.mkdir(parents=True, exist_ok=True)
            index_raw = json.dumps({'schema_version': 1,
                'kind': 'SUPPLEMENTAL_PUBLIC_Q_ARTIFACT_INDEX_V1', 'artifacts': []},
                sort_keys=True).encode() + b'\\n'
            index.write_bytes(index_raw)
            args = SimpleNamespace(command='close',
                _supplemental_q_index_sha256=hashlib.sha256(index_raw).hexdigest())
            with patch('campaign.require_gate'), patch('campaign.create_manifest') as create, patch('campaign.verify_manifest'):
                dispatch(args, root, cfg, root / 'action')
"""
assert old in s
(out/'test_campaign.py').write_text(s.replace(old,new))
# Bridge preflight fixture must use the exact immutable parent freeze/build retained before the mutable current freeze advanced.
p=src/'test_runtime99_controller_bridge.py'; s=p.read_text()
old="""        current_freeze_raw = (repo / gate.CONTROLLER_SOURCE_CURRENT[\"freeze\"][\"path\"]).read_bytes()
"""
new="""        immutable_parent = repo / \"Q/current-output-role-pretransition-source-bytes-v1\"
        current_freeze_raw = (immutable_parent / gate.CONTROLLER_SOURCE_CURRENT[\"freeze\"][\"path\"]).read_bytes()
"""
assert old in s
s=s.replace(old,new)
old="""            for rel in (\"evidence/source/freeze.json\", \"evidence/build/manifest.json\"):
                destination = root / rel
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(repo / rel, destination)
"""
new="""            for rel in (\"evidence/source/freeze.json\", \"evidence/build/manifest.json\"):
                destination = root / rel
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(immutable_parent / rel, destination)
"""
assert old in s
(out/'test_runtime99_controller_bridge.py').write_text(s.replace(old,new))
# Historical T witness integration must run against a physical fixture root. Restore the immutable old freeze by its pinned bytes,
# while copying every other referenced source/evidence artifact byte-for-byte. Never rewrite canonical or historical evidence.
p=src/'test_auxiliary_schema.py'; s=p.read_text()
old="""    @classmethod
    def setUpClass(cls):
        cls.cap = find_cap_root(__file__)
        cls.run_root = cls.cap / 'Q/current-t01-bootstrap-witness-v7/successful-run-42355289677/artifacts/current-t01-bootstrap-witness-v7-42355289677'
        cls.review = cls.cap / 'Q/current-t01-bootstrap-witness-v7/root-review-v7.json'
        cls.audit = cls.cap / 'Q/current-t01-bootstrap-witness-v7-raw-audit-v1/root-execution-v4/proof-v1.json'
"""
new="""    @classmethod
    def setUpClass(cls):
        cls.source_cap = Path(__import__('os').environ.get('EDINBURGH_TEST_SOURCE_ROOT') or find_cap_root(__file__)).resolve()
        cls.fixture_tmp = tempfile.TemporaryDirectory(prefix='historical-t01-physical-fixture-')
        cls.addClassCleanup(cls.fixture_tmp.cleanup)
        cls.cap = Path(cls.fixture_tmp.name) / 'fixture-root'
        cls.cap.mkdir()
        def copy_ref(ref, *, source=None):
            rel = Path(ref['path'])
            if rel.is_absolute() or '..' in rel.parts or any('reserve' in part for part in rel.parts):
                raise AssertionError('UNSAFE_HISTORICAL_TEST_FIXTURE_REF')
            from_path = (source or cls.source_cap) / rel
            if rel.as_posix() == 'evidence/source/freeze.json':
                from_path = cls.source_cap / 'Q/current-output-role-pretransition-source-bytes-v1/evidence/source/freeze.json'
            raw = from_path.read_bytes()
            if len(raw) != ref['bytes'] or hashlib.sha256(raw).hexdigest() != ref['sha256']:
                raise AssertionError('HISTORICAL_TEST_FIXTURE_REF_MISMATCH:' + rel.as_posix())
            target = cls.cap / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
            return target
        qsrc = cls.source_cap / 'Q/current-t01-bootstrap-witness-v7'
        qdst = cls.cap / 'Q/current-t01-bootstrap-witness-v7'
        shutil.copytree(qsrc, qdst, symlinks=False)
        review_src = qsrc / 'root-review-v7.json'
        review = json.loads(review_src.read_bytes())
        contract = json.loads((qsrc / 'contract-v7.json').read_bytes())
        refrows = list(review['pinned_files'].values())
        refrows.extend(contract['current_w_build'][name] for name in ('worker_zip_ref', 'build_manifest_ref', 'layer_zip_ref'))
        refrows.append(t_witness.CURRENT_RAW_AUDIT_REF)
        refrows.extend(t_witness.FIXED_WITNESS_REFS.values())
        refrows.append({'path': t_witness.REFERENCE['path'], 'bytes': (cls.source_cap / t_witness.REFERENCE['path']).stat().st_size,
                        'sha256': t_witness.REFERENCE['sha256']})
        for ref in refrows:
            copy_ref(ref)
        # Confirm the old root-freeze pin is served from the retained immutable snapshot, not current CAP freeze.
        freeze_pin = review['pinned_files']['worker_source_freeze']
        copied_freeze = cls.cap / freeze_pin['path']
        if hashlib.sha256(copied_freeze.read_bytes()).hexdigest() != freeze_pin['sha256']:
            raise AssertionError('HISTORICAL_FREEZE_SNAPSHOT_NOT_RESTORED')
        cls.run_root = cls.cap / 'Q/current-t01-bootstrap-witness-v7/successful-run-42355289677/artifacts/current-t01-bootstrap-witness-v7-42355289677'
        cls.review = cls.cap / 'Q/current-t01-bootstrap-witness-v7/root-review-v7.json'
        cls.audit = cls.cap / 'Q/current-t01-bootstrap-witness-v7-raw-audit-v1/root-execution-v4/proof-v1.json'
"""
assert old in s
(out/'test_auxiliary_schema.py').write_text(s.replace(old,new))
print(out)
