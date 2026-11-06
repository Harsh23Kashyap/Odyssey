"""Isolated unit coverage for the V18 predecessor bridge; no campaign writes."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PUBLISHER_PATH = Path(__file__).with_name("publish_runtime99_build_rekey_v2.py")
spec = importlib.util.spec_from_file_location("runtime99_build_rekey_v2_under_test", PUBLISHER_PATH)
publisher = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = publisher
spec.loader.exec_module(publisher)


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def encoded(doc: dict) -> bytes:
    return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()


def fixture():
    parent = {
        "source_freeze_sha256": "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084",
        **{name: "native-value" for name in publisher.NATIVE_FIELDS},
    }
    parent_raw = encoded(parent)
    parent_sha = digest(parent_raw)
    current = {
        **parent,
        "source_freeze_sha256": "a" * 64,
        "previous_build_manifest_sha256": parent_sha,
        "controller_transition": {
            "authority_sha256": "335eef2895f713f0f1365522ac0fb59bb02d9397153b52c43d1ece43148a53bd",
            "parent_build_sha256": parent_sha,
        },
    }
    current_raw = encoded(current)
    parent_ref = {"path": "parent.json", "bytes": len(parent_raw), "sha256": digest(parent_raw)}
    current_ref = {"path": "current.json", "bytes": len(current_raw), "sha256": digest(current_raw)}
    successor_freeze_ref = {"path": "successor-freeze.json", "bytes": 1, "sha256": "c" * 64}
    successor_build_ref = {"path": "successor-build.json", "bytes": 1, "sha256": "d" * 64}
    member_rows = [
        {"archive_member": f"other/{i}", "bytes": 1, "sha256": "e" * 64, "verified": True}
        for i in range(31)
    ]
    member_rows.extend([
        {"archive_member": "proofs/evidence/build/manifest.json", "bytes": len(current_raw),
         "sha256": current_ref["sha256"], "verified": True},
        {"archive_member": "controls/evidence/source/freeze.json", "bytes": 1,
         "sha256": "a" * 64, "verified": True},
    ])
    objects = []
    for i in range(6):
        body = bytes([i + 1])
        objects.append({
            "bytes": 1, "sha256": digest(body), "status": "FULL_GET_SHA256_VERIFIED",
            "get": {"http_status": 200, "body_bytes": 1, "body_sha256": digest(body)},
        })
    closure = {
        "schema": "runtime99-source-package-remote-closure-v4",
        "status": "SOURCE_PACKAGE_AND_SIX_SIDECARS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION",
        "source_freeze_sha256": "a" * 64,
        "build_manifest_sha256": current_ref["sha256"],
        "full_qualification_claim": False, "lambda_invoked": False,
        "deployment_authorized": False, "campaign_admission": False, "reserve_access": False,
        "source_archive": {"full_get_sha256_verified": True,
            "nested_member_audit": {"status": "ALL_33_NESTED_SOURCE_MEMBERS_VERIFIED",
                "member_count": 33, "members": member_rows}},
        "objects": objects,
    }
    closure_raw = encoded(closure)
    closure_ref = {"path": "closure.json", "bytes": len(closure_raw), "sha256": digest(closure_raw)}
    candidate = {
        "schema": "runtime99-canonical-build-predecessor-preservation-candidate-v2",
        "status": "PRESERVATION_CANDIDATE_NOT_ROOT_REVIEWED_NOT_PUBLISHED",
        "runtime_parent_build_ref": parent_ref,
        "canonical_predecessor_to_supersede_ref": current_ref,
        "canonical_predecessor_remote_closure_ref": closure_ref,
        "successor_source_freeze_ref": successor_freeze_ref,
        "successor_build_candidate_ref": successor_build_ref,
    }
    candidate_raw = encoded(candidate)
    candidate_ref = {"path": "candidate.json", "bytes": len(candidate_raw), "sha256": digest(candidate_raw)}
    return (parent_ref, parent_raw, current_ref, current_raw, closure_ref, closure_raw,
            candidate_ref, candidate_raw, successor_freeze_ref, successor_build_ref,
            closure, current, parent)


def call_fixture(fx):
    (parent_ref, parent_raw, current_ref, current_raw, closure_ref, closure_raw,
     candidate_ref, candidate_raw, freeze_ref, build_ref, *_rest) = fx
    with patch.object(publisher, "PARENT_BUILD_SHA256", parent_ref["sha256"]), \
         patch.object(publisher, "RUNTIME_PARENT_BUILD_REL", parent_ref["path"]), \
         patch.object(publisher, "CANONICAL_PREDECESSOR_SHA256", current_ref["sha256"]), \
         patch.object(publisher, "CANONICAL_BUILD_REL", current_ref["path"]), \
         patch.object(publisher, "CANONICAL_PREDECESSOR_CLOSURE_REL", closure_ref["path"]), \
         patch.object(publisher, "CANONICAL_PREDECESSOR_CLOSURE_SHA256", closure_ref["sha256"]), \
         patch.object(publisher, "PREDECESSOR_CANDIDATE_REL", candidate_ref["path"]), \
         patch.object(publisher, "PREDECESSOR_CANDIDATE_SHA256", candidate_ref["sha256"]), \
         patch.object(publisher, "V18_SOURCE_FREEZE_SHA256", "a" * 64):
        return publisher.validate_predecessor_chain(
            current_ref, current_raw, parent_ref, parent_raw,
            closure_ref, closure_raw, candidate_ref, candidate_raw,
            freeze_ref, build_ref)


class PredecessorValidationTests(unittest.TestCase):
    def test_exact_runtime_parent_current_predecessor_and_full_closure_accept(self):
        fx = fixture()
        result = call_fixture(fx)
        self.assertEqual(result["runtime_parent_build_ref"], fx[0])
        self.assertEqual(result["canonical_predecessor_ref"], fx[2])
        self.assertEqual(result["predecessor_closure_ref"], fx[4])

    def test_modified_runtime_parent_body_refuses(self):
        fx = list(fixture())
        fx[1] += b"x"
        with self.assertRaisesRegex(publisher.RekeyError, "RUNTIME_PARENT_BUILD_IDENTITY"):
            call_fixture(tuple(fx))

    def test_remote_closure_with_wrong_current_build_refuses(self):
        fx = list(fixture())
        closure = fx[10]
        closure["build_manifest_sha256"] = "f" * 64
        fx[5] = encoded(closure)
        fx[4] = {"path": fx[4]["path"], "bytes": len(fx[5]), "sha256": digest(fx[5])}
        # Candidate must still bind its closure ref; construct the exact changed fixture binding.
        candidate = json.loads(fx[7])
        candidate["canonical_predecessor_remote_closure_ref"] = fx[4]
        fx[7] = encoded(candidate)
        fx[6] = {"path": fx[6]["path"], "bytes": len(fx[7]), "sha256": digest(fx[7])}
        with self.assertRaisesRegex(publisher.RekeyError, "PREDECESSOR_CLOSURE_BINDING"):
            call_fixture(tuple(fx))

    def test_incomplete_sidecar_readback_refuses(self):
        fx = list(fixture())
        closure = fx[10]
        closure["objects"][0]["get"]["body_sha256"] = "f" * 64
        fx[5] = encoded(closure)
        fx[4] = {"path": fx[4]["path"], "bytes": len(fx[5]), "sha256": digest(fx[5])}
        candidate = json.loads(fx[7]); candidate["canonical_predecessor_remote_closure_ref"] = fx[4]
        fx[7] = encoded(candidate); fx[6] = {"path": fx[6]["path"], "bytes": len(fx[7]), "sha256": digest(fx[7])}
        with self.assertRaisesRegex(publisher.RekeyError, "PREDECESSOR_SIDECAR_FULL_GET"):
            call_fixture(tuple(fx))

    def test_native_field_drift_between_current_and_runtime_parent_refuses(self):
        fx = list(fixture())
        current = json.loads(fx[3]); current["bootstrap_sha256"] = "f" * 64
        fx[3] = encoded(current); fx[2] = {"path": fx[2]["path"], "bytes": len(fx[3]), "sha256": digest(fx[3])}
        closure = json.loads(fx[5]); closure["build_manifest_sha256"] = fx[2]["sha256"]
        for row in closure["source_archive"]["nested_member_audit"]["members"]:
            if row["archive_member"] == "proofs/evidence/build/manifest.json":
                row["bytes"], row["sha256"] = len(fx[3]), fx[2]["sha256"]
        fx[5] = encoded(closure); fx[4] = {"path": fx[4]["path"], "bytes": len(fx[5]), "sha256": digest(fx[5])}
        candidate = json.loads(fx[7]); candidate["canonical_predecessor_to_supersede_ref"] = fx[2]; candidate["canonical_predecessor_remote_closure_ref"] = fx[4]
        fx[7] = encoded(candidate); fx[6] = {"path": fx[6]["path"], "bytes": len(fx[7]), "sha256": digest(fx[7])}
        with self.assertRaisesRegex(publisher.RekeyError, "PREDECESSOR_NATIVE_FIELDS_DIVERGED"):
            call_fixture(tuple(fx))

    def test_actual_local_v18_evidence_chain_accepts(self):
        root = ROOT
        refs = {
            "current": {"path": publisher.CANONICAL_BUILD_REL, "bytes": 12278,
                        "sha256": publisher.CANONICAL_PREDECESSOR_SHA256},
            "parent": {"path": publisher.RUNTIME_PARENT_BUILD_REL, "bytes": 12278,
                       "sha256": publisher.PARENT_BUILD_SHA256},
            "closure": {"path": publisher.CANONICAL_PREDECESSOR_CLOSURE_REL, "bytes": 22485,
                        "sha256": publisher.CANONICAL_PREDECESSOR_CLOSURE_SHA256},
            "candidate": {"path": publisher.PREDECESSOR_CANDIDATE_REL, "bytes": 4511,
                          "sha256": publisher.PREDECESSOR_CANDIDATE_SHA256},
            "freeze": {"path": "evidence/source/freeze.json", "bytes": 15145652,
                       "sha256": "f693a310c76c48ed359cc51daf2a1fc6999421d153ebe02b1a44b633daf610d6"},
            "build": {"path": "Q/runtime99-controller-allowlist-v21/postfreeze-build-candidate-v1.json",
                      "bytes": 12278,
                      "sha256": "8f366f6d11a95b7ab385b666b34954522064a008e1c57824908ca82d07f5936b"},
        }
        raws = {name: (root / ref["path"]).read_bytes() for name, ref in refs.items()}
        result = publisher.validate_predecessor_chain(
            refs["current"], raws["current"], refs["parent"], raws["parent"],
            refs["closure"], raws["closure"], refs["candidate"], raws["candidate"],
            refs["freeze"], refs["build"])
        self.assertEqual(result["canonical_predecessor_ref"], refs["current"])
        self.assertEqual(result["predecessor_closure_ref"], refs["closure"])


if __name__ == "__main__":
    unittest.main()
