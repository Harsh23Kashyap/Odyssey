"""Inactive candidate retains current campaign Python/reference/auxiliary/source checks."""
# Import the existing operation environment; no command is executed by import.
from campaign import *

def verify_local_hosted(root, directory, contract_ref, review_ref):
    from hosted_adoption_execution_candidate import verified_native_prerequisites
    hosted_proof = verified_native_prerequisites(root, contract_ref, review_ref)
    reuse_identical_native_tests = False
    if reuse_identical_native_tests:
        from native_test_evidence_reuse import check_floor
        check_floor(root)
    before = source_identity(root, allow_pending_approvals=True)
    identity_path = Path(directory) / 'verified-source-identity.json'
    atomic_create_json(identity_path, before)
    subprocess_checked([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v'], root, directory, 'python-tests')
    reuse_path = None
    if hosted_proof:
        reuse_path = Path(directory) / 'hosted-native-test-adoption.json'
        reuse_proof = hosted_proof
        atomic_create_json(reuse_path, reuse_proof)
    elif reuse_identical_native_tests:
        from native_test_evidence_reuse import verify as verify_parent_native_tests
        reuse_path = Path(directory) / 'native-test-reuse.json'
        reuse_proof = verify_parent_native_tests(root, before)
        atomic_create_json(reuse_path, reuse_proof)
    else:
        fixture_environment = os.environ.copy()
        fixture_environment['CAPTURE_FIXTURE_EVIDENCE_DIR'] = str(Path(directory) / 'fixtures')
        subprocess_checked(['cargo', 'test', '--offline', '--locked', '--workspace', '--features', 'lambda', '-j', '4'], root, directory, 'rust-tests', env=fixture_environment)
        # These isolated manifests are in the frozen source closure but are not
        # Cargo workspace members. Run their suites explicitly so the source gate
        # cannot qualify a changed foundation using only the worker's tests.
        for name in ('telemetry-fixed-heap', 'telemetry-shared-ring'):
            subprocess_checked(['cargo', 'test', '--offline', '--locked', '--manifest-path',
                                f'crates/{name}/Cargo.toml'], root, directory, name + '-tests')
        subprocess_checked(['cargo', 'test', '--offline', '--locked', '--manifest-path', 'crates/granular-trace/Cargo.toml'], root, directory, 'recorder-tests')
    from auxiliary_schema import require_compatible
    auxiliary_schema_path = Path(directory) / 'auxiliary-schema-compatibility.json'
    require_compatible(root, auxiliary_schema_path)
    coverage = json.loads((Path(root) / 'evidence/references/coverage.json').read_text())
    references = [Path(root) / 'evidence/references' / f'{q}-SF{s}.json'
                  for q in ('Q1', 'Q3', 'Q6', 'Q9', 'Q18') for s in (1, 2, 5, 10)]
    if len(references) != 20 or any(not p.is_file() for p in references):
        raise ValueError('TWENTY_INDEPENDENT_REFERENCES_REQUIRED')
    checked = []
    for reference in references:
        data = json.loads(reference.read_text())
        if 'rows' not in data or 'sql_sha256' not in data:
            raise ValueError('INVALID_INDEPENDENT_REFERENCE')
        checked.append({'path': str(reference.relative_to(root)), 'sha256': digest(reference)})
    if source_identity(root, allow_pending_approvals=True) != before:
        raise ValueError('SOURCE_CHANGED_DURING_LOCAL_VERIFICATION; no successful gate may be issued')
    output = Path(directory) / 'local-checks.json'
    atomic_create_json(output, {'status': 'LOCAL_TESTS_AND_REFERENCES_PRESENT',
                               'native_test_execution': ('FRESH_HOSTED_NATIVE_TESTS_ADOPTED_NOT_LOCAL_EXECUTION'
                                   if hosted_proof else 'FRESH_RUST_TESTS_EXECUTED'),
                               'references': checked,
                               'cloud_readiness': 'REQUIRES_DEPLOYED_SMOKE_AND_TRACE_QUALIFICATION'})
    fixture_dir = Path(directory) / 'fixtures'
    fixture_assertions = sorted(fixture_dir.rglob('scenario-checks.json')) if fixture_dir.is_dir() else []
    fixture_markers = sorted(fixture_dir.rglob('fixture-passed.json')) if fixture_dir.is_dir() else []
    fixture_shapes = sorted(fixture_dir.rglob('shape-*.json')) if fixture_dir.is_dir() else []
    fixture_metrics = sorted(fixture_dir.rglob('metric-records.json')) if fixture_dir.is_dir() else []
    fixture_traces = sorted(fixture_dir.rglob('trace-index.json')) if fixture_dir.is_dir() else []
    status = 'VERIFIED_LOCAL_ONLY_WITH_REVIEWED_HOSTED_NATIVE_TESTS'
    extra = [reuse_path] if reuse_path else []
    if hosted_proof:
        extra.extend(root / rel for rel in hosted_proof['artifact_paths'])
    artifacts = list(dict.fromkeys([output, identity_path, auxiliary_schema_path, *references,
                                    *fixture_assertions, *fixture_markers, *fixture_shapes,
                                    *fixture_metrics, *fixture_traces, *extra]))
    return {'status': status, 'artifact_paths': artifacts}

