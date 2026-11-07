from pathlib import Path

src = Path(__file__).with_name("issue_graph_v4_document_candidate.py")
dst = Path(__file__).with_name("issue_graph_v4_document_candidate_v2.py")
s = src.read_text()
replacements = {
    'ISSUER_REL = "Q/runtime99-bridge-cap-graph-issuer-v4/issue_graph_v4_document_candidate.py"':
    'ISSUER_REL = "Q/runtime99-bridge-cap-graph-issuer-v4/issue_graph_v4_document_candidate_v2.py"',
    'MANIFEST_DEFAULT = "Q/runtime99-bridge-cap-graph-issuer-v4/issuer-input-manifest-v1.json"':
    'MANIFEST_DEFAULT = "Q/runtime99-bridge-cap-graph-issuer-v4/issuer-input-manifest-v2.json"',
    'DECISION_REL = "Q/runtime99-bridge-cap-graph-issuer-v4/root-decision-v1.json"':
    'DECISION_REL = "Q/runtime99-bridge-cap-graph-issuer-v4/root-decision-v2.json"',
    'RUN_ROOT = "Q/runtime99-bridge-cap-graph-issuer-v4/runs"':
    'RUN_ROOT = "Q/runtime99-bridge-cap-graph-issuer-v4/runs-v2"',
    'HISTORY_ROOT = "Q/runtime99-bridge-cap-graph-issuer-v4/history"':
    'HISTORY_ROOT = "Q/runtime99-bridge-cap-graph-issuer-v4/history-v2"',
    '"runtime_continuity": continuity,':
    '"runtime_continuity": {"contract_ref": continuity["continuity_contract_ref"], '
    '"verifier_ref": continuity["continuity_verifier_ref"], '
    '"result_ref": continuity["continuity_result_ref"]},',
}
for old, new in replacements.items():
    if s.count(old) != 1:
        raise SystemExit(f"replacement count mismatch: {old!r}: {s.count(old)}")
    s = s.replace(old, new)
dst.write_text(s)
print(dst)
