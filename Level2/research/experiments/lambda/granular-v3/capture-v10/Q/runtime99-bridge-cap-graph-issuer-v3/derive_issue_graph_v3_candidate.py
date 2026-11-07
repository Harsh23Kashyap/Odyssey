#!/usr/bin/env python3
"""Create an isolated v3 copy of the reviewed v2 issuer with published pins."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
V2 = ROOT / "Q/runtime99-bridge-cap-graph-issuer-v2/issue_graph.py"
OUT = HERE / "issue_graph_v3_candidate.py"


def main() -> None:
    if OUT.exists() or OUT.is_symlink():
        raise SystemExit("V3_ISSUER_ALREADY_EXISTS")
    text = V2.read_text()
    replacements = (
        ("runtime99-bridge-cap-graph-issuer-v2", "runtime99-bridge-cap-graph-issuer-v3"),
        ("root-decision-v2", "root-decision-v3"),
        ("ROOT_APPROVED_LOCAL_BRIDGE_CAP_GRAPH_WRITES_ONLY_V2", "ROOT_APPROVED_LOCAL_BRIDGE_CAP_GRAPH_WRITES_ONLY_V3"),
        ("plan-v2", "plan-v3"),
        ("runtime99-native-build-rekey-v2", "runtime99-native-build-rekey-v3"),
        ("BUILD_REKEY_TERMINAL_BYTES = 18553", "BUILD_REKEY_TERMINAL_BYTES = 18900"),
        ("Q/runtime99-controller-allowlist-v21/strict-source-transition-result-v1.json", "Q/runtime99-controller-allowlist-v22/strict-source-transition-result-v1.json"),
        ("Q/runtime99-controller-allowlist-v21/postfreeze-build-candidate-v1.json", "Q/runtime99-controller-allowlist-v22/postfreeze-build-candidate-v1.json"),
        ("evidence/actions/606b6f2b745d41348bb50c94c92f8bd1/terminal.json", "evidence/actions/cf0d886456224fce83aa7df337985b9e/terminal.json"),
        ("ec95237fb9d408eaae4d2a60fca90d624b6f06d543f6c457a2e22a8a5b3510c0", "82d6db6701fac72638ba5baa88dab9b4ae8df914868d3933ef483c8c5330d73e"),
        ("f693a310c76c48ed359cc51daf2a1fc6999421d153ebe02b1a44b633daf610d6", "e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1"),
        ("8f366f6d11a95b7ab385b666b34954522064a008e1c57824908ca82d07f5936b", "ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504"),
        ("5d63c0f2434d0de84a55c169290deb53b96b2cbe5bed02cf241027d5b9f42e5c", "f5e10e7022a899bcae45e8ee942f2d61b090b484f2e32cbd87b9a81f0abbe4d8"),
        ("CAP_V4_BYTES = 8318", "CAP_V4_BYTES = 9243"),
        ("SOURCE_GATE_BYTES = 18920", "SOURCE_GATE_BYTES = 18920"),
    )
    for old, new in replacements:
        if old == new:
            continue
        if old not in text:
            raise SystemExit("EXPECTED_V2_LITERAL_MISSING:" + old)
        text = text.replace(old, new)
    # The v2 byte count for freeze/build remains valid for the actual v3 publication.
    # Bind the current strict result exactly; its input is not the old v21 result.
    old_gate_sha = 'and binding.get("successor") == {"source_freeze_sha256": SUCCESSOR_FREEZE,'
    if text.count(old_gate_sha) != 1:
        raise SystemExit("STRICT_GATE_BINDING_ANCHOR_COUNT")
    insert = ('and digest(gate_raw) == "6d1a63d3cba1ab1c5f58d02798480ba1295831bbc5004b95fc1323ff0a8fa8fa"\n            ' + old_gate_sha)
    text = text.replace(old_gate_sha, insert, 1)
    # Replace v2 before-image hash and byte count literal with the exact current
    # pending cap candidate generated after retirement of the f69 graph.
    text = text.replace("CAP_V4_SHA = \"5d63c0f2434d0de84a55c169290deb53b96b2cbe5bed02cf241027d5b9f42e5c\"",
                        "CAP_V4_SHA = \"f5e10e7022a899bcae45e8ee942f2d61b090b484f2e32cbd87b9a81f0abbe4d8\"")
    text = text.replace("CAP_V4_BYTES = 8318", "CAP_V4_BYTES = 9243")
    # Pin the publication result separately from the terminal envelope.
    anchor = 'BUILD_REKEY_TERMINAL_SHA = "82d6db6701fac72638ba5baa88dab9b4ae8df914868d3933ef483c8c5330d73e"\n'
    if anchor not in text:
        raise SystemExit("PUBLICATION_RESULT_CONSTANT_ANCHOR")
    text = text.replace(anchor, anchor +
        'BUILD_REKEY_RESULT_REL = "evidence/actions/cf0d886456224fce83aa7df337985b9e/runtime99-native-build-rekey-publication.json"\n'
        'BUILD_REKEY_RESULT_BYTES = 24374\n'
        'BUILD_REKEY_RESULT_SHA = "6663f212b6d7afab42f4e6e617d91a274e213258194ecf56be60c5b6cf7662f8"\n', 1)
    OUT.write_text(text)
    OUT.chmod(0o644)
    raw = OUT.read_bytes()
    print(json.dumps({"status": "ISOLATED_V3_ISSUER_CANDIDATE_DERIVED_NOT_REVIEWED",
                      "path": OUT.relative_to(ROOT).as_posix(), "bytes": len(raw),
                      "sha256": hashlib.sha256(raw).hexdigest(),
                      "canonical_writes_performed": False}, sort_keys=True))


if __name__ == "__main__":
    main()
