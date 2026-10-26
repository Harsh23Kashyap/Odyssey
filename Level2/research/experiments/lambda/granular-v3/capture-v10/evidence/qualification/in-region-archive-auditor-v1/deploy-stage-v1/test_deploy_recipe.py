"""Offline contract tests for inspect/deploy call boundaries; fake clients only."""
from __future__ import annotations

import base64
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import deploy_auditor as deploy
from botocore.exceptions import ClientError


class FakeBody(io.BytesIO):
    pass


class FakeS3:
    def __init__(self, raw: bytes | None = None):
        self.raw = raw
        self.spec_source_sha = "e" * 64
        self.put_calls = []
        self.head_calls = []
        self.get_calls = []

    def _missing(self, name):
        raise ClientError({"Error": {"Code": "NoSuchKey"},
                           "ResponseMetadata": {"HTTPStatusCode": 404}}, name)

    def head_object(self, **kwargs):
        self.head_calls.append(kwargs)
        if self.raw is None:
            self._missing("HeadObject")
        return {"ContentLength": len(self.raw), "Metadata": {"sha256": hashlib.sha256(self.raw).hexdigest(),
                "source-manifest-sha256": self.spec_source_sha if hasattr(self, "spec_source_sha") else "e" * 64},
                "VersionId": "version-1", "ETag": '"etag-1"'}

    def get_object(self, **kwargs):
        self.get_calls.append(kwargs)
        if self.raw is None:
            self._missing("GetObject")
        return {"Body": FakeBody(self.raw), "ContentLength": len(self.raw)}

    def put_object(self, **kwargs):
        self.put_calls.append(kwargs)
        if self.raw is not None:
            raise ClientError({"Error": {"Code": "PreconditionFailed"},
                               "ResponseMetadata": {"HTTPStatusCode": 412}}, "PutObject")
        self.raw = bytes(kwargs["Body"])
        return {"VersionId": "version-1", "ETag": '"etag-1"'}


class FakeLambda:
    def __init__(self, spec, exists=False):
        self.spec = spec
        self.exists = exists
        self.get_calls = []
        self.create_calls = []
        self.forbidden_calls = []

    def get_function_configuration(self, **kwargs):
        self.get_calls.append(kwargs)
        if not self.exists and "Qualifier" not in kwargs:
            raise ClientError({"Error": {"Code": "ResourceNotFoundException"},
                               "ResponseMetadata": {"HTTPStatusCode": 404}}, "GetFunctionConfiguration")
        if not self.exists and kwargs.get("Qualifier") == "1":
            raise ClientError({"Error": {"Code": "ResourceNotFoundException"},
                               "ResponseMetadata": {"HTTPStatusCode": 404}}, "GetFunctionConfiguration")
        return {
            "FunctionName": self.spec["function_name"], "Version": kwargs.get("Qualifier", "$LATEST"),
            "Runtime": "python3.13", "Architectures": ["x86_64"],
            "Handler": "session_handler.lambda_handler", "Role": deploy.EXPECTED_ROLE,
            "MemorySize": 3072, "Timeout": 900, "EphemeralStorage": {"Size": 10240},
            "CodeSha256": self.spec["package_sha256_b64"], "Environment": {"Variables": self.spec["env"]},
            "State": "Active", "LastUpdateStatus": "Successful",
        }

    def create_function(self, **kwargs):
        self.create_calls.append(kwargs)
        self.exists = True
        return {"Version": "1", "CodeSha256": self.spec["package_sha256_b64"]}

    def __getattr__(self, name):
        if name in {"list_versions_by_function", "get_function", "update_function_code",
                    "update_function_configuration", "delete_function", "invoke"}:
            def blocked(*args, **kwargs):
                self.forbidden_calls.append(name)
                raise AssertionError("FORBIDDEN_LAMBDA_API:" + name)
            return blocked
        raise AttributeError(name)


class AmbiguousCreateLambda(FakeLambda):
    def create_function(self, **kwargs):
        self.create_calls.append(kwargs)
        self.exists = True
        raise TimeoutError("simulated lost CreateFunction response")


def sample_spec(tmp: Path, raw: bytes) -> dict:
    package_path = tmp / "auditor.zip"
    package_path.write_bytes(raw)
    package_sha = hashlib.sha256(raw).hexdigest()
    source_sha = "a" * 64
    dep_sha = "b" * 64
    config_sha = "c" * 64
    receipt_sha = "d" * 64
    manifest_sha = "e" * 64
    name = "harsh-lambda-granular-v3-r10-analysis-" + package_sha[:12]
    return {
        "auditor.zip": package_path,
        "config": {"function": {"memory_mb": 3072}},
        "receipt": {"workflow_scripts": {"package_builder.py": "1", "deploy_auditor.py": "2", "admission.py": "3"}},
        "package_sha256": package_sha,
        "package_sha256_b64": base64.b64encode(bytes.fromhex(package_sha)).decode("ascii"),
        "source_manifest_sha256": manifest_sha,
        "dependency_lock_sha256": dep_sha,
        "deployment_config_sha256": config_sha,
        "build_receipt_sha256": receipt_sha,
        "function_name": name,
        "function_arn": f"arn:aws:lambda:{deploy.EXPECTED_REGION}:{deploy.EXPECTED_ACCOUNT}:function:{name}",
        "object_key": f"{deploy.CAMPAIGN_PREFIX}/auditor-packages/{manifest_sha[:16]}/{package_sha}.zip",
        "zip_bytes": len(raw),
        "env": {"AUDITOR_CODE_SHA256": package_sha, "AUDITOR_SESSION_CONFIG": "{}"},
    }


class DeployRecipeTests(unittest.TestCase):
    def test_full_get_checks_exact_remote_package_sha_and_length(self):
        raw = b"auditor-zip-bytes"
        with tempfile.TemporaryDirectory() as tmp:
            spec = sample_spec(Path(tmp), raw)
            s3 = FakeS3(raw)
            s3.spec_source_sha = spec["source_manifest_sha256"]
            result = deploy.verify_s3_package(s3, spec, allow_absent=False)
            self.assertEqual(result["sha256"], spec["package_sha256"])
            self.assertEqual(result["bytes"], len(raw))
            self.assertEqual(s3.get_calls[0]["VersionId"], "version-1")

    def test_full_get_rejects_different_bytes_even_when_head_metadata_matches(self):
        raw = b"auditor-zip-bytes"
        with tempfile.TemporaryDirectory() as tmp:
            spec = sample_spec(Path(tmp), raw)
            wrong = b"auditor-zip-bytez"
            class SameMetadataWrongBody(FakeS3):
                def head_object(self, **kwargs):
                    self.head_calls.append(kwargs)
                    return {"ContentLength": len(raw), "Metadata": {"sha256": spec["package_sha256"],
                            "source-manifest-sha256": spec["source_manifest_sha256"]},
                            "VersionId": "version-1", "ETag": '"etag-1"'}
            s3 = SameMetadataWrongBody(wrong)
            with self.assertRaisesRegex(ValueError, "REMOTE_PACKAGE_FULL_GET_MISMATCH"):
                # Length and metadata pass; only full body SHA must catch the change.
                deploy.verify_s3_package(s3, spec, allow_absent=False)

    def test_inspect_uses_gets_only_and_never_invokes_or_mutates(self):
        raw = b"auditor-zip-bytes"
        with tempfile.TemporaryDirectory() as tmp:
            spec = sample_spec(Path(tmp), raw)
            s3, lam = FakeS3(), FakeLambda(spec)
            with patch.object(deploy, "identity_and_clients", return_value=({"Account": deploy.EXPECTED_ACCOUNT,
                    "Arn": "arn:aws:iam::356764711652:user/harsh"}, s3, lam)):
                result = deploy.inspect(spec)
            self.assertEqual(result["mutations"], 0)
            self.assertEqual(result["lambda_invocations"], 0)
            self.assertEqual(lam.create_calls, [])
            self.assertEqual(lam.forbidden_calls, [])
            self.assertEqual(len(lam.get_calls), 1)

    def test_apply_conditionally_uploads_and_creates_one_new_function_only(self):
        raw = b"auditor-zip-bytes"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec = sample_spec(root, raw)
            s3, lam = FakeS3(), FakeLambda(spec)
            review = {
                "status": "APPROVED", "action": "CREATE_ARCHIVE_AUDITOR",
                "package_sha256": spec["package_sha256"],
                "source_manifest_sha256": spec["source_manifest_sha256"],
                "dependency_lock_sha256": spec["dependency_lock_sha256"],
                "deployment_config_sha256": spec["deployment_config_sha256"],
                "build_receipt_sha256": spec["build_receipt_sha256"],
                "function_name": spec["function_name"], "s3_object_key": spec["object_key"],
                "workflow_scripts": spec["receipt"]["workflow_scripts"],
            }
            review_path = root / "root-review.json"
            review_path.write_bytes(deploy.canonical(review))
            with patch.object(deploy, "identity_and_clients", return_value=({"Account": deploy.EXPECTED_ACCOUNT}, s3, lam)):
                result = deploy.apply_deployment(spec, review_path, hashlib.sha256(review_path.read_bytes()).hexdigest(), root / "action")
            self.assertEqual(result["status"], "CREATED_AND_VERIFIED")
            self.assertEqual(len(s3.put_calls), 1)
            self.assertEqual(s3.put_calls[0]["IfNoneMatch"], "*")
            self.assertEqual(len(lam.create_calls), 1)
            self.assertEqual(lam.create_calls[0]["Publish"], True)
            self.assertEqual(lam.create_calls[0]["Code"]["S3ObjectVersion"], "version-1")
            self.assertEqual(lam.create_calls[0]["Tags"]["Name"], spec["function_name"])
            self.assertIn("Project", lam.create_calls[0]["Tags"])
            self.assertIn("Owner", lam.create_calls[0]["Tags"])
            self.assertTrue((root / "action/create-response.json").is_file())
            self.assertEqual(result["create_response_sha256"], deploy.file_sha(root / "action/create-response.json"))
            self.assertEqual(lam.forbidden_calls, [])
            self.assertEqual(result["lambda_invocations"], 0)

    def test_existing_function_is_never_overwritten(self):
        raw = b"auditor-zip-bytes"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec = sample_spec(root, raw)
            s3, lam = FakeS3(), FakeLambda(spec, exists=True)
            review = {
                "status": "APPROVED", "action": "CREATE_ARCHIVE_AUDITOR",
                "package_sha256": spec["package_sha256"],
                "source_manifest_sha256": spec["source_manifest_sha256"],
                "dependency_lock_sha256": spec["dependency_lock_sha256"],
                "deployment_config_sha256": spec["deployment_config_sha256"],
                "build_receipt_sha256": spec["build_receipt_sha256"],
                "function_name": spec["function_name"], "s3_object_key": spec["object_key"],
                "workflow_scripts": spec["receipt"]["workflow_scripts"],
            }
            review_path = root / "root-review.json"
            review_path.write_bytes(deploy.canonical(review))
            with patch.object(deploy, "identity_and_clients", return_value=({"Account": deploy.EXPECTED_ACCOUNT}, s3, lam)):
                with self.assertRaisesRegex(ValueError, "FUNCTION_NAME_ALREADY_EXISTS"):
                    deploy.apply_deployment(spec, review_path, hashlib.sha256(review_path.read_bytes()).hexdigest(), root / "action")
            self.assertEqual(lam.create_calls, [])

    def test_ambiguous_create_reconciles_unqualified_and_version_one_without_retry(self):
        raw = b"auditor-zip-bytes"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec = sample_spec(root, raw)
            s3, lam = FakeS3(), AmbiguousCreateLambda(spec)
            review = {
                "status": "APPROVED", "action": "CREATE_ARCHIVE_AUDITOR",
                "package_sha256": spec["package_sha256"],
                "source_manifest_sha256": spec["source_manifest_sha256"],
                "dependency_lock_sha256": spec["dependency_lock_sha256"],
                "deployment_config_sha256": spec["deployment_config_sha256"],
                "build_receipt_sha256": spec["build_receipt_sha256"],
                "function_name": spec["function_name"], "s3_object_key": spec["object_key"],
                "workflow_scripts": spec["receipt"]["workflow_scripts"],
            }
            review_path = root / "root-review.json"
            review_path.write_bytes(deploy.canonical(review))
            with patch.object(deploy, "identity_and_clients", return_value=({"Account": deploy.EXPECTED_ACCOUNT}, s3, lam)):
                result = deploy.apply_deployment(spec, review_path, hashlib.sha256(review_path.read_bytes()).hexdigest(), root / "action")
            self.assertEqual(result["status"], "AMBIGUOUS_CREATE_RESPONSE")
            self.assertEqual(result["published_version_1"]["version"], "1")
            self.assertTrue((root / "action/create-transport-error.json").is_file())
            self.assertEqual(len(lam.create_calls), 1)
            self.assertEqual([call.get("Qualifier") for call in lam.get_calls], [None, None, "1"])
            self.assertEqual(lam.forbidden_calls, [])

    def test_pending_is_inspectable_but_never_successfully_admitted(self):
        raw = b"auditor-zip-bytes"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec = sample_spec(root, raw)
            actual = FakeLambda(spec, exists=True).get_function_configuration(Qualifier="1")
            actual["State"] = "Pending"
            with self.assertRaisesRegex(ValueError, "FUNCTION_STATE_NOT_ACTIVE:Pending"):
                deploy.validate_function_config(actual, spec, "1")
            self.assertEqual(deploy.validate_function_config(actual, spec, "1", allow_pending=True)["state"], "Pending")


if __name__ == "__main__":
    unittest.main()
