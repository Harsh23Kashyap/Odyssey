import hashlib
import importlib.util
import json
from contextlib import nullcontext
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).with_name("run_bounded_readiness.py")
SPEC = importlib.util.spec_from_file_location("bounded_readiness_driver_tested", SCRIPT)
driver = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(driver)
# Historical V9 counters are a unit-test arithmetic fixture, never V10 admission.
driver.START = {'global_dispatches': 777, 'shared_readiness_dispatches': 145, 'local_readiness_dispatches': 44, 'local_readiness_outcomes': 44, 'auditor_session_dispatches': 15, 'auditor_session_outcomes': 15, 'accepted_attempts': 34}

CAPTURE_ROOT = next(path for path in Path(__file__).resolve().parents
                    if (path / "python/controller.py").is_file() and (path / "Cargo.toml").is_file())
SAVED_SESSION_ID = "59f13596-7ec5-44ec-84fa-01911384875d"
SAVED_DISPATCH_LINE_SHA256 = "fde26379768442825b61b60f11c5691dbd6b0bc54e8225d99b8c9710cc25f2d9"
SAVED_TERMINAL_SHA256 = "7420bb55bb3ab88d2e8728e30a84c6faf3ae3cda8a6cb86f46743b01ad65bcb8"


def preflight_attributed_new_actions(actions, before, argv):
    # A global directory delta can contain concurrent engineering commands.
    # The preflight itself must never create an action for its exact command.
    found = []
    for path in actions.iterdir():
        if not path.is_dir() or path.name in before:
            continue
        started = path / "started.json"
        if started.is_file() and json.loads(started.read_bytes()).get("argv") == argv:
            found.append(path.name)
    return found


class State:
    def __init__(self, *, complete=False, pending=False, available=True, cap=2,
                 dispatches=0, conditioning=0, retained=1):
        self.complete = complete
        self.pending = ["pending"] if pending else []
        self._available = available
        self.definition = {"cap": cap, "conditioning": conditioning, "retained": retained}
        self.dispatches = list(range(dispatches))

    def can_dispatch(self):
        return self._available


class SupervisedDriverTests(unittest.TestCase):
    def test_local_preflight_has_no_ack_or_cli_side_effects_and_stops_on_stale_deploy(self):
        root = CAPTURE_ROOT
        ack = root / "evidence/control/stop-resumed.json"
        runs = root / driver.DRIVER_EVIDENCE_ROOT / "runs"
        runs_before = sorted(p.name for p in runs.iterdir()) if runs.exists() else []
        actions = root / "evidence/actions"
        actions_before = sorted(p.name for p in actions.iterdir() if p.is_dir())
        ack_before = ack.read_bytes() if ack.exists() else None
        preflight_argv = [sys.executable, str(SCRIPT), "--root", str(root),
            "--qualification-sha", driver.QUALIFICATION_SHA256, "--preflight"]
        completed = subprocess.run(preflight_argv,
            cwd=root, capture_output=True, check=False,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertIn(completed.returncode, (0, 2))
        text = completed.stdout.decode() + completed.stderr.decode()
        doc = json.loads(text.strip().splitlines()[-1])
        if completed.returncode == 2:
            self.assertEqual(doc["status"], "READINESS_DRIVER_PREFLIGHT_OR_RUN_BLOCKED")
            self.assertEqual(doc["cli_invocations"], 0)
            self.assertTrue("GATE_INPUT_CHANGED" in doc["error_code"] or doc["error_code"] == "FINAL_CONTEXT_PINS_PENDING_ROOT_REVIEW")
        else:
            self.assertEqual(doc["status"], "LOCAL_READINESS_PREFLIGHT_PASSED_NO_CLI_OR_NETWORK")
        self.assertEqual(ack.read_bytes() if ack.exists() else None, ack_before)
        self.assertEqual(sorted(p.name for p in runs.iterdir()) if runs.exists() else [], runs_before)
        self.assertEqual(preflight_attributed_new_actions(actions, set(actions_before), preflight_argv), [])

    def test_preflight_inventory_allows_concurrent_actions_but_detects_own_command(self):
        with tempfile.TemporaryDirectory() as temporary:
            actions = Path(temporary)
            command = [sys.executable, str(SCRIPT), "--preflight"]
            concurrent = actions / ("a" * 32)
            concurrent.mkdir()
            (concurrent / "started.json").write_text(json.dumps({"argv": ["python", "other-tests.py"]}))
            self.assertEqual(preflight_attributed_new_actions(actions, set(), command), [])
            own = actions / ("b" * 32)
            own.mkdir()
            (own / "started.json").write_text(json.dumps({"argv": command}))
            self.assertEqual(preflight_attributed_new_actions(actions, set(), command), ["b" * 32])
            self.assertEqual(preflight_attributed_new_actions(actions, {"b" * 32}, command), [])

    def test_exact_start_snapshot_is_required(self):
        actual = {**driver.START, "attempt_ceiling": driver.GLOBAL_CEILING,
                  "readiness_allocation": driver.READINESS_ALLOCATION}
        driver.validate_baseline(actual)
        with self.assertRaisesRegex(driver.DriverError, "READINESS_START_BASELINE_CHANGED:global_dispatches"):
            driver.validate_baseline({**actual, "global_dispatches": 757})
        with self.assertRaisesRegex(driver.DriverError, "READINESS_START_BASELINE_CHANGED:accepted_attempts"):
            driver.validate_baseline({**actual, "accepted_attempts": 22})

    def test_counters_are_start_plus_verified_batch_deltas(self):
        batches = [
            {"batch": 1, "status": "BATCH_VERIFIED_SUCCESS", "verified_query_count": 2,
             "verified_session_count": 1, "verified_eligible_count": 2},
            {"batch": 2, "status": "BATCH_VERIFIED_SUCCESS", "verified_query_count": 2,
             "verified_session_count": 1, "verified_eligible_count": 2},
        ]
        result = driver.expected_counters(batches)
        self.assertEqual(result["global_dispatches"], 783)
        self.assertEqual(result["shared_readiness_dispatches"], 149)
        self.assertEqual(result["local_readiness_dispatches"], 48)
        self.assertEqual(result["auditor_session_dispatches"], 17)
        self.assertEqual(result["accepted_attempts"], 38)
        bad = [dict(batches[0], verified_session_count=0)]
        with self.assertRaisesRegex(driver.DriverError, "BATCH_SESSION_DELTA_INVALID"):
            driver.expected_counters(bad)
        with self.assertRaisesRegex(driver.DriverError, "BATCH_HISTORY_NOT_CONTIGUOUS_OR_VERIFIED"):
            driver.expected_counters([dict(batches[1], batch=2)])

    def test_batch_plan_selects_only_distinct_dispatchable_cells(self):
        order = [{"cell_id": "done"}, {"cell_id": "first"}, {"cell_id": "second"}]
        states = {"done": State(complete=True), "first": State(), "second": State()}
        self.assertEqual(driver.select_success_cells(order, states, 2), ["first", "second"])
        states["second"].pending = ["unresolved"]
        with self.assertRaisesRegex(driver.DriverError, "PENDING_READINESS_ATTEMPT_PRESENT"):
            driver.select_success_cells(order, states, 2)
        with self.assertRaisesRegex(driver.DriverError, "READINESS_SUCCESS_CELL_SIMULATION_ASSUMPTION_CHANGED"):
            driver.select_success_cells(order, {"done": State(complete=True), "first": State(conditioning=1),
                                                 "second": State()}, 1)

    def test_new_outcomes_must_be_eligible_and_match_planned_cells(self):
        dispatches = [{"attempt_id": "a", "block": "readiness", "cell_id": "Q1"}]
        qualification = {key: True for key in driver.QUALIFICATION_FLAGS}
        qualification["qualification_errors"] = []
        outcomes = [{"attempt_id": "a", "block": "readiness", "cell_id": "Q1",
                     "qualification": qualification,
                     "observation": {"query_success": True, "correctness_success": True}}]
        driver.validate_success_outcomes(dispatches, outcomes, ["Q1"])
        failed = json.loads(json.dumps(outcomes))
        failed[0]["qualification"]["trace_complete"] = False
        with self.assertRaisesRegex(driver.DriverError, "BATCH_OUTCOME_NOT_FULLY_ELIGIBLE"):
            driver.validate_success_outcomes(dispatches, failed, ["Q1"])
        with self.assertRaisesRegex(driver.DriverError, "BATCH_CELL_NOT_IN_REVIEWED_PLAN"):
            driver.validate_success_outcomes(dispatches, outcomes, ["Q2"])
        repeated = [{**dispatches[0], "attempt_id": "b"}]
        repeated_outcomes = [{**outcomes[0], "attempt_id": "b"}]
        with self.assertRaisesRegex(driver.DriverError, "BATCH_DID_NOT_COMPLETE_REVIEWED_DISTINCT_CELLS"):
            driver.validate_success_outcomes(dispatches + repeated, outcomes + repeated_outcomes, ["Q1", "Q1"])

    def test_fullget_session_evidence_requires_all_local_object_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            objects = []
            for i in range(4):
                rel = f"proofs/object-{i}.json"
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                raw = f"object-{i}".encode()
                path.write_bytes(raw)
                objects.append({"path": rel, "bytes": len(raw),
                                "sha256": hashlib.sha256(raw).hexdigest(),
                                "verification": "DOWNLOADED_FULL_OBJECT_SHA256"})
            total_bytes = sum(obj["bytes"] for obj in objects)
            evidence = {"schema_version": 1, "status": "ROOT_RECONCILED_CLOSED_SUCCESS",
                        "session_id": "sid", "terminal_status": "COMPLETED",
                        "worker_or_auditor_invocations_performed": 0, "jobs_succeeded": 1,
                        "jobs_failed": 0, "job_refs": [{"attempt_id": "query"}], "objects": objects}
            evidence["session_full_get_bytes"] = total_bytes
            evidence["total_full_get_bytes"] = total_bytes
            evidence_path = root / "proofs/terminal-evidence.json"
            evidence_path.write_text(json.dumps(evidence))
            terminal = {"evidence_path": str(evidence_path.relative_to(root)),
                        "session_id": "sid",
                        "evidence_sha256": hashlib.sha256(evidence_path.read_bytes()).hexdigest()}
            validated = driver.validate_terminal_proofs(root, terminal)
            self.assertEqual(len(validated["objects"]), 4)
            mismatched = dict(terminal, session_id="other")
            with self.assertRaisesRegex(driver.DriverError, "AUDITOR_TERMINAL_SESSION_ID_MISMATCH"):
                driver.validate_terminal_proofs(root, mismatched)
            objects[0]["verification"] = "HEAD_ONLY"
            evidence_path.write_text(json.dumps(evidence))
            terminal["evidence_sha256"] = hashlib.sha256(evidence_path.read_bytes()).hexdigest()
            with self.assertRaisesRegex(driver.DriverError, "AUDITOR_TERMINAL_OBJECT_NOT_FULLGET_VERIFIED"):
                driver.validate_terminal_proofs(root, terminal)

    def _saved_nonreserve_fixture(self):
        ledger = CAPTURE_ROOT / "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl"
        dispatch = terminal = None
        dispatch_line_sha = None
        for line in ledger.read_bytes().splitlines(keepends=True):
            row = json.loads(line)
            if row.get("attempt_id") != SAVED_SESSION_ID:
                continue
            if row.get("record_type") == "DISPATCH":
                dispatch = row
                dispatch_line_sha = hashlib.sha256(line).hexdigest()
            elif row.get("record_type") in ("OUTCOME", "RESOLUTION"):
                terminal = row
        self.assertIsNotNone(dispatch)
        self.assertIsNotNone(terminal)
        self.assertEqual(dispatch_line_sha, SAVED_DISPATCH_LINE_SHA256)
        self.assertEqual(terminal["evidence_sha256"], SAVED_TERMINAL_SHA256)
        evidence = driver.validate_terminal_proofs(CAPTURE_ROOT, terminal)
        return dispatch, terminal, evidence

    def test_real_saved_analysis_session_proves_scope_from_start_jobs_and_end(self):
        dispatch, terminal, evidence = self._saved_nonreserve_fixture()
        self.assertNotIn("reserve_integrity_only", dispatch)
        query_ids = {ref["attempt_id"] for ref in evidence["job_refs"]}
        self.assertEqual(driver.validate_nonreserve_session(
            CAPTURE_ROOT, dispatch, terminal, evidence, SAVED_SESSION_ID, query_ids), query_ids)
        with self.assertRaisesRegex(driver.DriverError, "AUDITOR_TERMINAL_DISPATCH_HASH_MISMATCH"):
            driver.validate_nonreserve_session(
                CAPTURE_ROOT, dispatch, {**terminal, "dispatch_sha256": "0" * 64},
                evidence, SAVED_SESSION_ID, query_ids)
        changed = json.loads(json.dumps(evidence))
        changed["analysis_ledger_sha256_before_terminal_append"] = "0" * 64
        with self.assertRaisesRegex(driver.DriverError,
                                    "AUDITOR_SCOPE_ANALYSIS_LEDGER_PREFIX_BINDING_MISMATCH"):
            driver.validate_nonreserve_session(
                CAPTURE_ROOT, dispatch, terminal, changed, SAVED_SESSION_ID, query_ids)
        changed = json.loads(json.dumps(evidence))
        changed["job_refs"][0]["query_dispatch_sha256"] = "0" * 64
        with self.assertRaisesRegex(driver.DriverError, "AUDITOR_SCOPE_QUERY_LEDGER_BINDING_MISMATCH"):
            driver.validate_nonreserve_session(
                CAPTURE_ROOT, dispatch, terminal, changed, SAVED_SESSION_ID, query_ids)

    def test_evidence_paths_reject_symlinked_parent(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "root"
            outside = Path(temporary) / "outside"
            root.mkdir(); outside.mkdir()
            (outside / "proof.json").write_text("{}")
            (root / "evidence").symlink_to(outside, target_is_directory=True)
            with self.assertRaisesRegex(driver.DriverError, "EVIDENCE_PATH_ESCAPES_CAPTURE"):
                driver._rooted_regular_file(root, "evidence/proof.json", "EVIDENCE_PATH_ESCAPES_CAPTURE")

    def test_real_saved_session_rejects_reserve_or_missing_boundary_mode(self):
        dispatch, terminal, evidence = self._saved_nonreserve_fixture()
        query_ids = {ref["attempt_id"] for ref in evidence["job_refs"]}
        with self.assertRaisesRegex(driver.DriverError, "RESERVE_SESSION_IN_READINESS_BATCH"):
            driver.validate_nonreserve_session(
                CAPTURE_ROOT, {**dispatch, "reserve_integrity_only": True}, terminal, evidence,
                SAVED_SESSION_ID, query_ids)

        for mode in ("INTEGRITY_ONLY", None):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                modified = json.loads(json.dumps(evidence))
                for relative in ("evidence/raw/readiness.jsonl", driver.ANALYSIS_LEDGER_RELATIVE):
                    destination = root / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes((CAPTURE_ROOT / relative).read_bytes())
                for proof in modified["objects"]:
                    source = CAPTURE_ROOT / proof["path"]
                    destination = root / proof["path"]
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(source.read_bytes())
                job_proof = next(p for p in modified["objects"]
                                 if p["key"].endswith("/jobs/job-00000000.json"))
                job_path = root / job_proof["path"]
                job = json.loads(job_path.read_text())
                if mode is None:
                    job.pop("mode", None)
                else:
                    job["mode"] = mode
                job_path.write_text(json.dumps(job, sort_keys=True) + "\n")
                raw = job_path.read_bytes()
                digest = hashlib.sha256(raw).hexdigest()
                old_bytes = job_proof["bytes"]
                job_proof.update(bytes=len(raw), sha256=digest)
                delta = len(raw) - old_bytes
                modified["session_full_get_bytes"] += delta
                modified["total_full_get_bytes"] += delta
                modified["session_full_get_bytes"] = sum(p["bytes"] for p in modified["objects"])
                modified["total_full_get_bytes"] = modified["session_full_get_bytes"]
                for ref in modified["job_refs"]:
                    for proof in ref["objects"]:
                        if proof["key"] == job_proof["key"]:
                            proof.update(bytes=len(raw), sha256=digest)
                with self.assertRaisesRegex(driver.DriverError,
                        "AUDITOR_SCOPE_NONRESERVE_ANALYSIS_MODE_UNPROVEN"):
                    driver.validate_nonreserve_session(
                        root, dispatch, terminal, modified, SAVED_SESSION_ID, query_ids)

    def test_ledger_prefix_allows_append_but_rejects_mutation_truncation_and_reorder(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ledger.jsonl"
            original = b'{"n":1}\n{"n":2}\n'
            path.write_bytes(original)
            snapshot = driver.snapshot_ledger_prefix(path)
            path.write_bytes(original + b'{"n":3}\n')
            driver.verify_ledger_prefix(path, snapshot)

            cases = {
                "overwrite": b'{"n":9}\n{"n":2}\n',
                "truncate": b'{"n":1}\n',
                "reorder": b'{"n":2}\n{"n":1}\n',
            }
            for name, changed in cases.items():
                with self.subTest(name=name):
                    path.write_bytes(changed)
                    with self.assertRaises(driver.DriverError):
                        driver.verify_ledger_prefix(path, snapshot)

    def test_repeated_cli_names_get_immutable_batch_specific_dns_paths(self):
        first = driver.dns_log_relative("run-1", "batch-01", "readiness-cli")
        second = driver.dns_log_relative("run-1", "batch-02", "readiness-cli")
        self.assertNotEqual(first, second)
        self.assertIn("controller-network-dns-v1/readiness-bounded-driver-v10/", first)
        self.assertIn("run-1/batch-01/readiness-cli/dns-events.jsonl", first)
        self.assertIn("run-1/batch-02/readiness-cli/dns-events.jsonl", second)
        self.assertEqual(driver.driver_run_path(Path("/capture"), "run-1"),
                         Path("/capture/evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v10/runs/run-1"))

    def _saved_nonreserve_fixture(self):
        ledger = CAPTURE_ROOT / "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl"
        dispatch = terminal = None
        dispatch_line_sha = None
        for line in ledger.read_bytes().splitlines(keepends=True):
            row = json.loads(line)
            if row.get("attempt_id") != SAVED_SESSION_ID:
                continue
            if row.get("record_type") == "DISPATCH":
                dispatch = row
                dispatch_line_sha = hashlib.sha256(line).hexdigest()
            elif row.get("record_type") in ("OUTCOME", "RESOLUTION"):
                terminal = row
        self.assertIsNotNone(dispatch)
        self.assertIsNotNone(terminal)
        self.assertEqual(dispatch_line_sha, SAVED_DISPATCH_LINE_SHA256)
        self.assertEqual(terminal["evidence_sha256"], SAVED_TERMINAL_SHA256)
        evidence = driver.validate_terminal_proofs(CAPTURE_ROOT, terminal)
        return dispatch, terminal, evidence

    def test_failure_terminal_receipt_is_written_once(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            instance = object.__new__(driver.SupervisedReadinessDriver)
            instance.root = root
            instance.run_id = "run-id"
            instance.run_dir = root / "run"
            instance.run_dir.mkdir()
            instance.progress_path = instance.run_dir / "progress.jsonl"
            instance.qualification_sha = driver.QUALIFICATION_SHA256
            instance._write_failure_terminal(driver.DriverError("AUDITOR_SCOPE_NONRESERVE_ANALYSIS_MODE_UNPROVEN"))
            terminal_path = instance.run_dir / "driver-terminal.json"
            original = terminal_path.read_bytes()
            terminal = json.loads(original)
            self.assertEqual(terminal["status"], "DRIVER_STOPPED_WITHOUT_COMPLETION")
            self.assertEqual(terminal["failure_code"], "AUDITOR_SCOPE_NONRESERVE_ANALYSIS_MODE_UNPROVEN")
            instance._write_failure_terminal(driver.DriverError("DIFFERENT_ERROR"))
            self.assertEqual(terminal_path.read_bytes(), original)

    def test_readiness_cli_failure_retires_the_ack_before_stopping(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            instance = object.__new__(driver.SupervisedReadinessDriver)
            instance.root = root
            instance.run_id = "run-id"
            instance.run_dir = root / "run"
            instance.run_dir.mkdir()
            instance.progress_path = instance.run_dir / "progress.jsonl"
            instance.qualification_sha = driver.QUALIFICATION_SHA256
            readiness_path = root / "evidence/raw/readiness.jsonl"
            readiness_path.parent.mkdir(parents=True)
            readiness_path.write_bytes(b"")
            analysis_path = root / "evidence/analysis-ledger.jsonl"
            analysis_path.parent.mkdir(parents=True, exist_ok=True)
            analysis_path.write_bytes(b"")
            ack_path = root / "evidence/control/stop-resumed.json"

            class Campaign:
                @staticmethod
                def campaign_lock(_root):
                    return nullcontext()

                @staticmethod
                def configuration(_root):
                    return {"campaign_id": "fixture"}

            class Controller:
                ARCHIVE_AUDITOR_SESSION_LEDGER = analysis_path

                @staticmethod
                def shared_budget_lock(_root, _config):
                    return nullcontext()

                @staticmethod
                def ledger_path(_root, block):
                    return readiness_path if block == "readiness" else root / "evidence/raw" / f"{block}.jsonl"

            instance.campaign = Campaign()
            instance.controller = Controller()
            state = {"dispatches": [], "outcomes": [], "config": {},
                "order": [{"cell_id": "cell-a"}], "states": {"cell-a": State()},
                "deployment": {}, "cohort": {"identity": {}}}
            instance._current_state = lambda: state
            instance._assert_expected = lambda *_args, **_kwargs: None
            def make_ack(batch_dir, *_args, **_kwargs):
                ack_path.parent.mkdir(parents=True, exist_ok=True)
                review_path = batch_dir / "root-reviewed-batch.json"
                review_path.write_text(json.dumps({"run_id": "run-id", "batch": 1}) + "\n")
                ack = {"operation": "RESUME_AFTER_REVIEW",
                    "review_path": str(review_path.relative_to(root)),
                    "review_sha256": driver.sha256(review_path),
                    "stop_request_sha256": driver.STOP_REQUEST_SHA256}
                ack_path.write_text(json.dumps(ack, sort_keys=True) + "\n")
                return batch_dir / "review.json", ack_path
            instance._create_batch_review_and_ack = make_ack
            archived = []
            def archive_ack(path, _batch, _config):
                archived.append(path.read_bytes())
                path.unlink()
                return {"status": "RETIRED"}
            instance._archive_ack_under_locks = archive_ack
            def fail_readiness_cli(batch_dir, command_id, _target, _args):
                terminal = batch_dir / "commands" / command_id / "terminal.json"
                terminal.parent.mkdir(parents=True, exist_ok=True)
                terminal.write_text(json.dumps({"status": "FAILED"}))
                raise driver.DriverError("CLI_NONZERO_EXIT:readiness-cli")
            instance._invoke = fail_readiness_cli
            with self.assertRaisesRegex(driver.DriverError, "CLI_NONZERO_EXIT:readiness-cli"):
                instance._run_batch(1, {"accepted_delta": 0}, [])
            self.assertTrue(archived)
            self.assertFalse(ack_path.exists())

    def test_ack_lifetime_cleanup_covers_progress_oserror_and_keyboardinterrupt(self):
        from types import SimpleNamespace

        for site, failure in (("progress", OSError("progress disk error")),
                              ("invoke-oserror", OSError("invoke disk error")),
                              ("invoke-interrupt", KeyboardInterrupt())):
            with self.subTest(site=site), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                instance = object.__new__(driver.SupervisedReadinessDriver)
                instance.root = root
                instance.run_id = "run-id"
                instance.run_dir = root / "run"
                instance.run_dir.mkdir()
                instance.progress_path = instance.run_dir / "progress.jsonl"
                instance.qualification_sha = driver.QUALIFICATION_SHA256
                readiness_path = root / "evidence/raw/readiness.jsonl"
                readiness_path.parent.mkdir(parents=True)
                readiness_path.write_bytes(b"")
                analysis_path = root / "evidence/analysis-ledger.jsonl"
                analysis_path.parent.mkdir(parents=True, exist_ok=True)
                analysis_path.write_bytes(b"")
                ack_path = root / "evidence/control/stop-resumed.json"
                class Campaign:
                    @staticmethod
                    def campaign_lock(_root): return nullcontext()
                    @staticmethod
                    def configuration(_root): return {"campaign_id": "fixture"}
                class Controller:
                    ARCHIVE_AUDITOR_SESSION_LEDGER = analysis_path
                    @staticmethod
                    def shared_budget_lock(_root, _config): return nullcontext()
                    @staticmethod
                    def ledger_path(_root, block):
                        return readiness_path if block == "readiness" else analysis_path
                instance.campaign = Campaign()
                instance.controller = Controller()
                state = {"dispatches": [], "outcomes": [], "config": {},
                    "order": [{"cell_id": "cell-a"}], "states": {"cell-a": State()},
                    "deployment": {}, "cohort": {"identity": {}}}
                instance._current_state = lambda: state
                instance._assert_expected = lambda *_args, **_kwargs: None
                def make_ack(batch_dir, *_args, **_kwargs):
                    ack_path.parent.mkdir(parents=True, exist_ok=True)
                    review_path = batch_dir / "root-reviewed-batch.json"
                    review_path.write_text(json.dumps({"run_id": "run-id", "batch": 1}) + "\n")
                    ack = {"operation": "RESUME_AFTER_REVIEW",
                        "review_path": str(review_path.relative_to(root)),
                        "review_sha256": driver.sha256(review_path),
                        "stop_request_sha256": driver.STOP_REQUEST_SHA256}
                    ack_path.write_text(json.dumps(ack, sort_keys=True) + "\n")
                    return review_path, ack_path
                instance._create_batch_review_and_ack = make_ack
                archived = []
                def archive_ack(path, _batch, _config):
                    archived.append(path.read_bytes())
                    path.unlink()
                    return {"status": "RETIRED"}
                instance._archive_ack_under_locks = archive_ack
                def fail_invoke(_batch_dir, _command_id, _target, _args):
                    raise failure
                instance._invoke = fail_invoke
                if site == "progress":
                    with patch.object(driver, "_append_event", side_effect=failure):
                        with self.assertRaises(type(failure)):
                            instance._run_batch(1, {"accepted_delta": 0}, [])
                else:
                    with self.assertRaises(type(failure)):
                        instance._run_batch(1, {"accepted_delta": 0}, [])
                self.assertTrue(archived)
                self.assertFalse(ack_path.exists())

    def test_ack_creation_acceptance_failure_retires_written_ack_and_preserves_body(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            instance = object.__new__(driver.SupervisedReadinessDriver)
            instance.root = root
            instance.run_id = "run-id"
            instance.qualification_sha = driver.QUALIFICATION_SHA256
            stop_path = root / "evidence/control/stop-request.json"
            stop_path.parent.mkdir(parents=True)
            stop_path.write_bytes(b"reviewed stop request\n")
            config_path = root / "config/campaign.json"
            config_path.parent.mkdir(parents=True)
            config_path.write_text("{}\n")
            readiness_path = root / "evidence/raw/readiness.jsonl"
            readiness_path.parent.mkdir(parents=True)
            readiness_path.write_bytes(b"")
            class Campaign:
                @staticmethod
                def campaign_lock(_root): return nullcontext()
                @staticmethod
                def atomic_create_json(path, value):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(driver.json_bytes(value))
            class Controller:
                ARCHIVE_AUDITOR_SESSION_LEDGER = "evidence/analysis-ledger.jsonl"
                @staticmethod
                def shared_budget_lock(_root, _config): return nullcontext()
                @staticmethod
                def ledger_path(_root, _block): return readiness_path
                @staticmethod
                def stop_requested(_root, _config): return {"status": "REJECTED"}
            instance.campaign = Campaign()
            instance.controller = Controller()
            batch_dir = root / "evidence/batch-01"
            batch_dir.mkdir(parents=True)
            state = {"config": {}, "dispatches": [], "outcomes": [], "accepted": 0,
                     "cohort": {"identity": {}}}
            with patch.object(driver, "STOP_REQUEST_SHA256", driver.sha256(stop_path)):
                with self.assertRaisesRegex(driver.DriverError, "BATCH_ACK_NOT_ACCEPTED_BY_CONTROLLER"):
                    instance._create_batch_review_and_ack(batch_dir, 1,
                        {"accepted_delta": 0}, state, ["cell-a"], 1, {}, [])
            ack_path = root / "evidence/control/stop-resumed.json"
            self.assertFalse(ack_path.exists())
            history = list((root / "evidence/control/history").glob("stop-resumed.json.*.json"))
            self.assertEqual(len(history), 1)
            ack = json.loads(history[0].read_bytes())
            self.assertEqual(ack["operation"], "RESUME_AFTER_REVIEW")
            self.assertTrue((batch_dir / "retired-stop-ack.json").is_file())

    def test_ack_retirement_error_falls_back_to_history_before_unlink(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            instance = object.__new__(driver.SupervisedReadinessDriver)
            instance.root = root
            instance.run_id = "run-id"
            batch_dir = root / "evidence/batch-01"
            batch_dir.mkdir(parents=True)
            ack_path = root / "evidence/control/stop-resumed.json"
            ack_path.parent.mkdir(parents=True)
            review_path = batch_dir / "root-reviewed-batch.json"
            review_path.write_text(json.dumps({"run_id": "run-id", "batch": 1}) + "\n")
            ack = {"operation": "RESUME_AFTER_REVIEW",
                "review_path": str(review_path.relative_to(root)),
                "review_sha256": driver.sha256(review_path),
                "stop_request_sha256": driver.STOP_REQUEST_SHA256}
            ack_path.write_text(json.dumps(ack, sort_keys=True) + "\n")
            instance.campaign = type("Campaign", (), {"campaign_lock": staticmethod(lambda _root: nullcontext())})()
            instance.controller = type("Controller", (), {
                "shared_budget_lock": staticmethod(lambda _root, _config: nullcontext())})()
            def fail_archive(*_args):
                raise OSError("history write failed")
            instance._archive_ack_under_locks = fail_archive
            original = OSError("batch failed")
            instance._retire_owned_ack_after_exception(ack_path, batch_dir, {}, original)
            self.assertFalse(ack_path.exists())
            digest = hashlib.sha256(json.dumps(ack, sort_keys=True).encode() + b"\n").hexdigest()
            history = root / "evidence/control/history" / f"stop-resumed.json.{digest}.json"
            self.assertEqual(history.read_bytes(), json.dumps(ack, sort_keys=True).encode() + b"\n")

    def test_guard_failure_writes_one_immutable_terminal_receipt(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            instance = object.__new__(driver.SupervisedReadinessDriver)
            instance.root = root
            instance.run_id = "run-id"
            instance.run_dir = root / "run"
            instance.run_dir.mkdir()
            instance.progress_path = instance.run_dir / "progress.jsonl"
            instance.qualification_sha = driver.QUALIFICATION_SHA256
            instance._write_failure_terminal(driver.DriverError("AUDITOR_SCOPE_NONRESERVE_ANALYSIS_MODE_UNPROVEN"))
            terminal_path = instance.run_dir / "driver-terminal.json"
            original = terminal_path.read_bytes()
            terminal = json.loads(original)
            self.assertEqual(terminal["status"], "DRIVER_STOPPED_WITHOUT_COMPLETION")
            self.assertEqual(terminal["failure_code"], "AUDITOR_SCOPE_NONRESERVE_ANALYSIS_MODE_UNPROVEN")
            instance._write_failure_terminal(driver.DriverError("DIFFERENT_ERROR"))
            self.assertEqual(terminal_path.read_bytes(), original)

if __name__ == "__main__":
    unittest.main()
