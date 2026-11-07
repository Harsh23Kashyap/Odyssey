from __future__ import annotations

import base64
import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("deploy_output_role.py")
SPEC = importlib.util.spec_from_file_location("deploy_output_role", MODULE_PATH)
deploy = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(deploy)

MATERIALIZER_PATH = deploy.CAP / "Q/current-auxiliary-role-materializer-v1/materialize_output_role.py"
MAT_SPEC = importlib.util.spec_from_file_location("output_role_materializer", MATERIALIZER_PATH)
materializer = importlib.util.module_from_spec(MAT_SPEC)
assert MAT_SPEC and MAT_SPEC.loader
MAT_SPEC.loader.exec_module(materializer)


def write_doc(root: Path, rel: str, doc: dict) -> dict:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = deploy._json_bytes(doc)
    path.write_bytes(raw)
    return {"path": rel, "bytes": len(raw), "sha256": deploy._sha(raw)}


class FakeClientError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeSTS:
    def __init__(self, account="356764711652", arn=deploy.EXPECTED_PRINCIPAL_ARN):
        self.account, self.arn = account, arn
        self.calls = 0

    def get_caller_identity(self):
        self.calls += 1
        return {"Account": self.account, "Arn": self.arn}


class FakeLambda:
    def __init__(self, candidate: dict, journal: Path, *, initially_present=False,
                 ambiguous_first=False, create_race=False, conflict_first=False,
                 configuration_drift_first=False):
        self.candidate = candidate
        self.journal = journal
        self.meta = type("Meta", (), {"region_name": candidate["region"]})()
        self.configs: dict[str, dict] = {}
        self.tags: dict[str, dict] = {}
        self.create_calls: list[dict] = []
        self.name_checks: list[str] = []
        self.ambiguous_first = ambiguous_first
        self.create_race = create_race
        self.conflict_first = conflict_first
        self.configuration_drift_first = configuration_drift_first
        if initially_present:
            name = candidate["function_candidates"][0]["function_name"]
            self._install(candidate["function_candidates"][0])

    def get_layer_version_by_arn(self, *, Arn):
        sha = self.candidate["output_worker_identity"]["layer_ref"]["sha256"]
        return {"LayerVersionArn": Arn,
                "Content": {"CodeSha256": base64.b64encode(bytes.fromhex(sha)).decode(),
                            "Location": "https://signed.invalid/secret"},
                "CompatibleRuntimes": ["provided.al2023"],
                "CompatibleArchitectures": ["x86_64"]}

    def get_function_configuration(self, *, FunctionName, Qualifier=None):
        self.name_checks.append(FunctionName)
        config = self.configs.get(FunctionName)
        if config is None:
            raise FakeClientError("ResourceNotFoundException")
        return copy.deepcopy(config)

    def get_function(self, **kwargs):
        raise AssertionError("deployment tool must not use GetFunction or capture signed Code.Location")

    def _install(self, proposed):
        memory = proposed["memory_mb"]
        name = proposed["function_name"]
        package_sha = self.candidate["output_worker_identity"]["package_ref"]["sha256"]
        config = copy.deepcopy(proposed["configuration_template"])
        config.update({"CodeSha256": base64.b64encode(bytes.fromhex(package_sha)).decode(),
                       "Version": "1", "State": "Active", "LastUpdateStatus": "Successful",
                       "FunctionArn": deploy._function_arn(self.candidate, name) + ":1"})
        config["Layers"] = [{"Arn": arn, "CodeSize": 1} for arn in config.get("Layers", [])]
        self.configs[name] = config
        self.tags[name] = deploy._expected_tags(self.candidate, memory)
        return config

    def create_function(self, **kwargs):
        self.create_calls.append(kwargs)
        name = kwargs["FunctionName"]
        memory = kwargs["MemorySize"]
        started = self.journal / f"create-m{memory}-attempt-1-started.json"
        if len(self.create_calls) == 1:
            assert started.is_file()
            record = json.loads(started.read_text())
            assert record["status"] == "STARTED_BEFORE_SINGLE_CREATE_FUNCTION_API_ATTEMPT"
        if self.create_race and len(self.create_calls) == 1:
            # A competing creator appears after complete initial absence checks.
            second = self.candidate["function_candidates"][1]
            self._install(second)
        if self.conflict_first and len(self.create_calls) == 1:
            raise FakeClientError("ResourceConflictException")
        proposed = next(row for row in self.candidate["function_candidates"] if row["function_name"] == name)
        config = self._install(proposed)
        if self.configuration_drift_first and len(self.create_calls) == 1:
            config["Timeout"] -= 1
        response = {"FunctionArn": config["FunctionArn"], "Version": "1",
                    "CodeSha256": config["CodeSha256"], "Code": {"Location": "https://signed.invalid/secret"}}
        if self.ambiguous_first and len(self.create_calls) == 1:
            raise TimeoutError("simulated lost response after commit")
        return response

    def list_tags(self, *, Resource):
        name = Resource.rsplit(":function:", 1)[-1]
        return {"Tags": copy.deepcopy(self.tags[name])}

    def list_versions_by_function(self, *, FunctionName, MaxItems):
        assert type(MaxItems) is int and MaxItems == 50
        if FunctionName not in self.configs:
            raise FakeClientError("ResourceNotFoundException")
        return {"Versions": [copy.deepcopy(self.configs[FunctionName])]}


def make_review(candidate_ref: dict, candidate: dict, journal_path: str, *, resume=False,
                reconciliation_ref=None) -> dict:
    review = {
        "schema": "current-output-role-resume-review-v1" if resume else "current-output-role-create-review-v1",
        "status": "ROOT_REVIEWED_RESUME_EXACT_OUTPUT_ROLE_CREATE" if resume else "ROOT_REVIEWED_EXACT_TWO_OUTPUT_FUNCTION_CREATES",
        "reviewed_by": "root", "candidate_ref": candidate_ref,
        "account": candidate["account"], "region": candidate["region"], "profile": candidate["profile"],
        "function_names": [row["function_name"] for row in candidate["function_candidates"]],
        "package_sha256": candidate["output_worker_identity"]["package_ref"]["sha256"],
        "layer_arn": candidate["main_identity"]["telemetry_layer_arn"],
        "layer_sha256": candidate["output_worker_identity"]["layer_ref"]["sha256"],
        "source_manifest_ref": candidate["output_worker_identity"]["source_manifest_ref"],
        "source_manifest_sha256": candidate["output_worker_identity"]["source_manifest_ref"]["sha256"],
        "role_build_binding_ref": candidate["output_worker_identity"]["role_build_binding_ref"],
        "role_build_binding_sha256": candidate["output_worker_identity"]["role_build_binding_ref"]["sha256"],
        "main_identity": candidate["main_identity"],
        "current_controller_source_identity": candidate["current_controller_source_identity"],
        "deployment_tool_sha256": deploy._sha_file(MODULE_PATH),
        "journal_path": journal_path,
        "tags_by_function": {row["function_name"]: deploy._expected_tags(candidate, row["memory_mb"])
                              for row in candidate["function_candidates"]},
        "deployment_authorized": True, "function_creation_authorized": True,
        "function_invocation_authorized": False, "layer_publish_authorized": False,
        "update_or_delete_authorized": False, "event_source_authorized": False,
        "function_url_authorized": False, "provisioned_concurrency_authorized": False,
        "admission_evidence_refs": deploy._required_admission_refs(candidate),
        "read_only_preflight_ref": deploy._ref(deploy.CAP, deploy.READONLY_PREFLIGHT_REL),
        "preflight_identity_ref": deploy._ref(deploy.CAP, "Q/current-output-role-live-preflight-v1/identity.json"),
    }
    if resume:
        review["reconciliation_ref"] = reconciliation_ref
    return review


class DeploymentToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.candidate_ref = deploy._candidate_ref(deploy.CAP)
        cls.candidate = deploy.load_candidate(deploy.CAP, cls.candidate_ref)

    def test_candidate_and_source_review_hashes_are_pinned(self):
        self.assertEqual(self.candidate_ref["sha256"], deploy.CANDIDATE_SHA)
        self.assertEqual(self.candidate["output_worker_identity"]["source_manifest_ref"]["sha256"],
                         "13285c62e000909415cdc6b2c71ef1ff10d011a6cb0b2e73da9cdf1716b704b9")
        changed = dict(self.candidate_ref, sha256="0" * 64)
        with self.assertRaisesRegex(deploy.DeploymentRefusal, "CANDIDATE_REF_NOT_PINNED"):
            deploy.load_candidate(deploy.CAP, changed)

    def test_missing_or_unreviewed_create_authority_refuses(self):
        with tempfile.TemporaryDirectory(prefix="output-role-deploy-test-", dir=deploy.CAP / deploy.OUT) as tmp:
            base = Path(tmp)
            ref = write_doc(deploy.CAP, f"{base.relative_to(deploy.CAP)}/bad-review.json", {
                "schema": "not-a-root-review", "status": "DRAFT_ONLY"})
            with self.assertRaisesRegex(deploy.DeploymentRefusal, "ROOT_CREATE_REVIEW_REQUIRED"):
                deploy.validate_review(deploy.CAP, self.candidate_ref, self.candidate, ref)

    def test_wrong_account_principal_layer_and_region_fail_closed(self):
        client = FakeLambda(self.candidate, Path("/tmp/no-journal"))
        with self.assertRaisesRegex(deploy.DeploymentRefusal, "FRESH_ACCOUNT_OR_PRINCIPAL_MISMATCH"):
            deploy._assert_live_account_and_layer(FakeSTS(arn="arn:aws:iam::356764711652:user/other"),
                                                   client, self.candidate)
        self.assertEqual(deploy._assert_live_account_and_layer(FakeSTS(), client, self.candidate)["principal_arn"],
                         deploy.EXPECTED_PRINCIPAL_ARN)

    def test_request_matches_pinned_botocore_lambda_service_model(self):
        try:
            from botocore.session import Session
            from botocore.validate import ParamValidator
        except ImportError:
            self.skipTest("run this test in the pinned boto3/botocore environment")
        service = Session().get_service_model("lambda")
        candidate = self.candidate
        package_ref = candidate["output_worker_identity"]["package_ref"]
        package = deploy._safe_file(deploy.CAP, package_ref["path"]).read_bytes()
        operation = service.operation_model("CreateFunction")
        request = deploy._create_request(candidate, 1769, package)
        report = ParamValidator().validate(request, operation.input_shape)
        self.assertFalse(report.has_errors(), str(report.generate_report()))
        list_shape = service.operation_model("ListVersionsByFunction").input_shape
        self.assertEqual(list_shape.members["MaxItems"].type_name, "integer")
        self.assertIs(type(request["Publish"]), bool)
        self.assertEqual(request["Layers"], [candidate["main_identity"]["telemetry_layer_arn"]])
        self.assertEqual(request["Tags"]["Project"], "EdinburghLambdaGranularV3")

    def test_initial_create_prechecks_both_names_and_journals_before_each_create(self):
        with tempfile.TemporaryDirectory(prefix="output-role-deploy-test-", dir=deploy.CAP / deploy.OUT) as tmp:
            base = Path(tmp)
            run_rel = (base / "runs" / "create-test").relative_to(deploy.CAP).as_posix()
            journal = deploy.CAP / run_rel
            review_ref = write_doc(deploy.CAP, f"{base.relative_to(deploy.CAP)}/review.json",
                                   make_review(self.candidate_ref, self.candidate, run_rel))
            client = FakeLambda(self.candidate, journal)
            result = deploy.deploy_reviewed(deploy.CAP, self.candidate_ref, review_ref,
                                            journal, FakeSTS(), client)
            self.assertEqual(len(client.create_calls), 2)
            self.assertEqual(client.name_checks[:2], [r["function_name"] for r in self.candidate["function_candidates"]])
            self.assertEqual(result["status"], "TWO_OUTPUT_FUNCTIONS_PUBLISHED_READBACK_REVIEW_PENDING")
            self.assertFalse(result["campaign_admission"])
            self.assertEqual(result["function_invocation_count"], 0)
            self.assertTrue((journal / "output-deployment-index-v1.json").is_file())
            self.assertTrue((journal / "getfunction-readbacks-v1.json").is_file())
            for memory in deploy.MEMORIES:
                self.assertTrue((journal / f"create-m{memory}-attempt-{1 if memory == 1769 else 2}-started.json").is_file())
            self.assertFalse(any("signed.invalid" in p.read_text(errors="ignore")
                                 for p in journal.rglob("*.json")))
            readbacks_ref = result["getfunction_readbacks_ref"]
            index_ref = result["deployment_index_ref"]
            readback_review_ref = write_doc(deploy.CAP, f"{base.relative_to(deploy.CAP)}/readback-review.json", {
                "schema": "current-output-role-live-readback-review-v1",
                "status": "ROOT_REVIEWED_CURRENT_OUTPUT_ROLE_READBACKS",
                "candidate_sha256": self.candidate_ref["sha256"],
                "index_ref": index_ref, "readbacks_ref": readbacks_ref})
            index, readbacks, _ = materializer.validate_live_readbacks(
                deploy.CAP, self.candidate, index_ref=index_ref, readbacks_ref=readbacks_ref,
                root_review_ref=readback_review_ref)
            self.assertEqual([row["memory_mb"] for row in index["functions"]], list(deploy.MEMORIES))
            self.assertEqual(readbacks["function_invocation_count"], 0)

    def test_existing_name_or_race_stops_without_retry_or_second_create(self):
        with tempfile.TemporaryDirectory(prefix="output-role-deploy-test-", dir=deploy.CAP / deploy.OUT) as tmp:
            base = Path(tmp); run_rel = (base / "runs" / "race").relative_to(deploy.CAP).as_posix()
            journal = deploy.CAP / run_rel
            review_ref = write_doc(deploy.CAP, f"{base.relative_to(deploy.CAP)}/review.json",
                                   make_review(self.candidate_ref, self.candidate, run_rel))
            client = FakeLambda(self.candidate, journal, create_race=True)
            with self.assertRaisesRegex(deploy.DeploymentRefusal, "OUTPUT_FUNCTION_NAME_APPEARED_AFTER_PREFLIGHT"):
                deploy.deploy_reviewed(deploy.CAP, self.candidate_ref, review_ref,
                                       journal, FakeSTS(), client)
            self.assertEqual(len(client.create_calls), 1)

    def test_preexisting_name_aborts_before_first_mutation(self):
        with tempfile.TemporaryDirectory(prefix="output-role-deploy-test-", dir=deploy.CAP / deploy.OUT) as tmp:
            base = Path(tmp); run_rel = (base / "runs" / "preexisting").relative_to(deploy.CAP).as_posix()
            journal = deploy.CAP / run_rel
            review_ref = write_doc(deploy.CAP, f"{base.relative_to(deploy.CAP)}/review.json",
                                   make_review(self.candidate_ref, self.candidate, run_rel))
            client = FakeLambda(self.candidate, journal, initially_present=True)
            with self.assertRaisesRegex(deploy.DeploymentRefusal, "OUTPUT_FUNCTION_NAME_ALREADY_EXISTS"):
                deploy.deploy_reviewed(deploy.CAP, self.candidate_ref, review_ref,
                                       journal, FakeSTS(), client)
            self.assertEqual(client.create_calls, [])

    def test_explicit_create_conflict_is_recorded_without_retry(self):
        with tempfile.TemporaryDirectory(prefix="output-role-deploy-test-", dir=deploy.CAP / deploy.OUT) as tmp:
            base = Path(tmp); run_rel = (base / "runs" / "conflict").relative_to(deploy.CAP).as_posix()
            journal = deploy.CAP / run_rel
            review_ref = write_doc(deploy.CAP, f"{base.relative_to(deploy.CAP)}/review.json",
                                   make_review(self.candidate_ref, self.candidate, run_rel))
            client = FakeLambda(self.candidate, journal, conflict_first=True)
            with self.assertRaisesRegex(deploy.DeploymentRefusal, "CREATE_REFUSED_CONFLICT"):
                deploy.deploy_reviewed(deploy.CAP, self.candidate_ref, review_ref,
                                       journal, FakeSTS(), client)
            self.assertEqual(len(client.create_calls), 1)
            terminal = json.loads((journal / "create-m1769-attempt-1-terminal.json").read_text())
            self.assertEqual(terminal["status"], "CREATE_REFUSED_CONFLICT")

    def test_readback_configuration_drift_stops_second_create(self):
        with tempfile.TemporaryDirectory(prefix="output-role-deploy-test-", dir=deploy.CAP / deploy.OUT) as tmp:
            base = Path(tmp); run_rel = (base / "runs" / "drift").relative_to(deploy.CAP).as_posix()
            journal = deploy.CAP / run_rel
            review_ref = write_doc(deploy.CAP, f"{base.relative_to(deploy.CAP)}/review.json",
                                   make_review(self.candidate_ref, self.candidate, run_rel))
            client = FakeLambda(self.candidate, journal, configuration_drift_first=True)
            with self.assertRaisesRegex(deploy.DeploymentRefusal, "PUBLISHED_CONFIGURATION_MISMATCH"):
                deploy.deploy_reviewed(deploy.CAP, self.candidate_ref, review_ref,
                                       journal, FakeSTS(), client)
            self.assertEqual(len(client.create_calls), 1)
            terminal = json.loads((journal / "create-m1769-attempt-1-terminal.json").read_text())
            self.assertEqual(terminal["status"], "CREATE_FUNCTION_PUBLISHED")

    def test_ambiguous_create_is_recorded_and_never_retried_automatically(self):
        with tempfile.TemporaryDirectory(prefix="output-role-deploy-test-", dir=deploy.CAP / deploy.OUT) as tmp:
            base = Path(tmp); run_rel = (base / "runs" / "ambiguous").relative_to(deploy.CAP).as_posix()
            journal = deploy.CAP / run_rel
            review_ref = write_doc(deploy.CAP, f"{base.relative_to(deploy.CAP)}/review.json",
                                   make_review(self.candidate_ref, self.candidate, run_rel))
            client = FakeLambda(self.candidate, journal, ambiguous_first=True)
            with self.assertRaisesRegex(deploy.DeploymentRefusal, "CREATE_OUTCOME_UNKNOWN_NO_RETRY"):
                deploy.deploy_reviewed(deploy.CAP, self.candidate_ref, review_ref,
                                       journal, FakeSTS(), client)
            self.assertEqual(len(client.create_calls), 1)
            terminal = json.loads((journal / "create-m1769-attempt-1-terminal.json").read_text())
            self.assertEqual(terminal["status"], "CREATE_OUTCOME_UNKNOWN_NO_RETRY")
            reconciliation = deploy.reconcile_readonly(client, self.candidate, self.candidate_ref)
            self.assertEqual([row["state"] for row in reconciliation["functions"]],
                             ["MATCHED_PUBLISHED_VERSION", "CONFIRMED_ABSENT"])
            self.assertEqual(reconciliation["aws_mutations"], 0)

    def test_resume_requires_root_review_of_readonly_reconciliation(self):
        with tempfile.TemporaryDirectory(prefix="output-role-deploy-test-", dir=deploy.CAP / deploy.OUT) as tmp:
            base = Path(tmp); run_rel = (base / "runs" / "resume").relative_to(deploy.CAP).as_posix()
            journal = deploy.CAP / run_rel
            initial_review_ref = write_doc(deploy.CAP, f"{base.relative_to(deploy.CAP)}/initial-review.json",
                                           make_review(self.candidate_ref, self.candidate, run_rel))
            client = FakeLambda(self.candidate, journal, ambiguous_first=True)
            with self.assertRaisesRegex(deploy.DeploymentRefusal, "CREATE_OUTCOME_UNKNOWN_NO_RETRY"):
                deploy.deploy_reviewed(deploy.CAP, self.candidate_ref, initial_review_ref,
                                       journal, FakeSTS(), client)
            rec = deploy.reconcile_readonly(client, self.candidate, self.candidate_ref)
            rec_ref = write_doc(deploy.CAP, f"{base.relative_to(deploy.CAP)}/reconciliation.json", rec)
            resume_path = run_rel
            resume_review_ref = write_doc(deploy.CAP, f"{base.relative_to(deploy.CAP)}/resume-review.json",
                make_review(self.candidate_ref, self.candidate, resume_path, resume=True,
                            reconciliation_ref=rec_ref))
            result = deploy.deploy_reviewed(deploy.CAP, self.candidate_ref, resume_review_ref,
                                            journal, FakeSTS(), client, resume=True,
                                            reconciliation_ref=rec_ref)
            self.assertEqual(len(client.create_calls), 2)
            self.assertEqual(result["status"], "TWO_OUTPUT_FUNCTIONS_PUBLISHED_READBACK_REVIEW_PENDING")


if __name__ == "__main__":
    unittest.main(verbosity=2)
