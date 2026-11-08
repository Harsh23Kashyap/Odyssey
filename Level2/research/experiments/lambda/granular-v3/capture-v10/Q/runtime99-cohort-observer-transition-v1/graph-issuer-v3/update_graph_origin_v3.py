from pathlib import Path

BASE = Path(__file__).resolve().parent
PREFLIGHT = BASE / "preflight_v3.py"
ISSUER = BASE / "issue_graph_input_manifest_v3.py"
EMITTER = BASE / "emit_graph_pack_v3.py"

# These are versioned Q-only copies. The V2 graph issuer remains untouched.
p = PREFLIGHT
s = p.read_text()
s = s.replace(
    '"parent_v8_closure_ref", "parent_v8_root_review_ref",',
    '"parent_v8_closure_ref", "parent_v8_root_review_ref",\n    "t01_source_freeze_snapshot_ref", "t01_pretransition_snapshot_receipt_ref",',
    1,
)
s = s.replace(
    '"parent_v8_root_review_ref": "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/root-s3-preservation-review-v8.json",',
    '"parent_v8_root_review_ref": "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/root-s3-preservation-review-v8.json",\n'
    '    "t01_source_freeze_snapshot_ref": "Q/current-output-role-pretransition-source-bytes-v1/evidence/source/freeze.json",\n'
    '    "t01_pretransition_snapshot_receipt_ref": "Q/current-output-role-pretransition-source-bytes-v1/receipt-v1.json",',
    1,
)
s=s.replace(
    '"metadata_publisher_source_ref": "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v1/publish_runtime99_cohort_observer_build_rekey_v1.py",',
    '"metadata_publisher_source_ref": "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v1/publish_runtime99_build_rekey_v7_candidate.py",',
    1,
)
p.write_text(s)

# Add explicit validation that the two new input refs are present in the V9
# reviewed package input and are exact members of the verified V9 archive.
s = p.read_text()
needle = 'def _check_source_package(root: Path, refs: dict) -> dict:\n'
helper = '''T01_PRETRANSITION_REFS = {
    "t01_source_freeze_snapshot_ref": {
        "path": "Q/current-output-role-pretransition-source-bytes-v1/evidence/source/freeze.json",
        "bytes": 15145652,
        "sha256": "c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c",
    },
    "t01_pretransition_snapshot_receipt_ref": {
        "path": "Q/current-output-role-pretransition-source-bytes-v1/receipt-v1.json",
        "bytes": 1502,
        "sha256": "f2cd45994d73bf7cb0e5c98b2a7aedebeb71091e725bbf18a2e99b5a46aebe3b",
    },
}
T01_PRETRANSITION_ARCHIVE_MEMBERS = {
    "t01_source_freeze_snapshot_ref": "proofs/t01-pretransition/source-freeze.json",
    "t01_pretransition_snapshot_receipt_ref": "proofs/t01-pretransition/receipt.json",
}


def _verify_t01_pretransition_package_refs(root: Path, refs: dict,
                                           package_input: dict,
                                           member_by_name: dict) -> dict:
    supplied_refs = package_input.get("refs")
    if supplied_refs is None:
        supplied_refs = package_input
    _need(isinstance(supplied_refs, dict), "T01_INPUT_REFS")
    result = {}
    for key, expected in T01_PRETRANSITION_REFS.items():
        _fixed_ref(root, refs.get(key), expected, key, 32 * 1024 * 1024)
        _need(supplied_refs.get(key) == expected, "T01_PACKAGE_INPUT_REF:" + key)
        member = member_by_name.get(T01_PRETRANSITION_ARCHIVE_MEMBERS[key])
        _need(isinstance(member, dict)
              and member.get("bytes") == expected["bytes"]
              and member.get("sha256") == expected["sha256"]
              and member.get("verified") is True,
              "T01_PACKAGE_ARCHIVE_MEMBER:" + key)
        result[key] = expected
    return result


'''
assert needle in s
s=s.replace(needle,helper+needle,1)
needle2='    member_by_name = {row["archive_member"]: row for row in member_rows}\n'
assert needle2 in s
s=s.replace(needle2,needle2+'    _verify_t01_pretransition_package_refs(root, refs, package_input, member_by_name)\n',1)
p.write_text(s)

p=ISSUER
s=p.read_text()
s=s.replace('Q/runtime99-cohort-observer-transition-v1/graph-issuer/preflight_v2.py','Q/runtime99-cohort-observer-transition-v1/graph-issuer-v3/preflight_v3.py')
s=s.replace('Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v1/publish_runtime99_cohort_observer_build_rekey_v1.py','Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v1/publish_runtime99_build_rekey_v7_candidate.py')
s=s.replace('Q/runtime99-cohort-observer-transition-v1/graph-issuer/actual-input-manifest-v1.json','Q/runtime99-cohort-observer-transition-v1/graph-issuer-v3/actual-input-manifest-v2.json')
s=s.replace('"parent_v8_closure_ref", "parent_v8_root_review_ref", "source_package_input_manifest_ref",',
'''"parent_v8_closure_ref", "parent_v8_root_review_ref",\n    "t01_source_freeze_snapshot_ref", "t01_pretransition_snapshot_receipt_ref",\n    "source_package_input_manifest_ref",''',1)
s=s.replace('"metadata_publication_protocol_ref": file_ref(root,',
'''"t01_source_freeze_snapshot_ref": source_package_refs.get("t01_source_freeze_snapshot_ref"),
        "t01_pretransition_snapshot_receipt_ref": source_package_refs.get("t01_pretransition_snapshot_receipt_ref"),
        "metadata_publication_protocol_ref": file_ref(root,''',1)
# Read package input using exact closure ref before constructing graph input refs.
needle='    source_package_archive_ref = package_manifest.get("archive")\n'
assert needle in s
s=s.replace(needle,needle+'    source_package_input = ref_json(root, package_input_ref, 2 * 1024 * 1024)\n    source_package_refs = source_package_input.get("refs")\n    if source_package_refs is None:\n        source_package_refs = source_package_input\n    need(isinstance(source_package_refs, dict), "SOURCE_PACKAGE_INPUT_REFS")\n',1)
p.write_text(s)

p=EMITTER
s=p.read_text()
s=s.replace("Q/runtime99-cohort-observer-transition-v1/graph-issuer/preflight_v2.py", "Q/runtime99-cohort-observer-transition-v1/graph-issuer-v3/preflight_v3.py")
s=s.replace("Q/runtime99-cohort-observer-transition-v1/graph-issuer/emit_graph_pack_v3.py", "Q/runtime99-cohort-observer-transition-v1/graph-issuer-v3/emit_graph_pack_v3.py")
p.write_text(s)
