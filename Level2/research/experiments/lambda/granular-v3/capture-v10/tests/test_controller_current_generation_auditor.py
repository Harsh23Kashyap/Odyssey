import sys
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
import controller


CAMPAIGN = "lambda-granular-v3-capture-r10"


def generation():
    return SimpleNamespace(
        source_freeze_sha256="1" * 64,
        build_manifest_sha256="2" * 64,
        worker_package_sha256="3" * 64,
        telemetry_layer_sha256="4" * 64,
        function_prefix="harsh-r10-g111111111111-22222222",
    )


def local_selection():
    g = generation()
    return {
        "mode": "LOCAL_FULL_GET_BOOTSTRAP",
        "cell_id": "Q3-sf2-m10240-n1",
        "current_generation": {
            "source_freeze_sha256": g.source_freeze_sha256,
            "build_manifest_sha256": g.build_manifest_sha256,
            "worker_package_sha256": g.worker_package_sha256,
            "telemetry_layer_sha256": g.telemetry_layer_sha256,
            "function_prefix": g.function_prefix,
        },
        "deployment_index_sha256": "5" * 64,
        "remaining_dispatches_for_cell": 2,
        "trace_enabled_required": True,
        "campaign_admission": False,
    }


def remote_selection():
    result = local_selection()
    result.update({
        "mode": "REMOTE_SESSION",
        "activation_path": "evidence/qualification/current-generation-auditor-bootstrap-v1/activation-review-v1.json",
        "activation_sha256": "6" * 64,
        "auditor_binding_sha256": "7" * 64,
        "auditor_binding": {"function_arn": "arn:aws:lambda:us-west-1:123456789012:function:a:7"},
        "live_configuration_verified": {"version": "7"},
    })
    return result


class CurrentGenerationAuditorControllerTests(unittest.TestCase):
    def test_only_verified_reference_hash_quarantine_selects_local_full_get_trace_path(self):
        import copy
        import application_timing
        cap = ROOT
        attempt = cap / 'evidence/attempts/faults/FAULT-reference_hash_mismatch-n2/454b63b8-3deb-42bb-9ca3-24e18dd3b7a8'
        request = json.loads((attempt / 'request.json').read_text())
        response = json.loads((attempt / 'invoke-response.bin').read_text())
        observation = json.loads((attempt / 'objects/2c2cff59bd0ab0409da5f27ec58cb3f9cf1a9783fc3678cbcb0633bae4d6720d').read_text())
        self.assertTrue(application_timing._is_controlled_reference_identity_fault(request, observation))
        ref = response['application_completion_artifact']
        mirrored = {
            'sha256': ref['sha256'], 'bytes': ref['bytes'],
            'remote_verification': {
                'verification': 'DOWNLOADED_FULL_OBJECT_SHA256', 'bucket': ref['bucket'],
                'key': ref['key'], 'sha256': ref['sha256'], 'bytes': ref['bytes']}}
        observation['application_timing_quarantine'] = {
            'classification': 'EXPECTED_CONTROLLED_REFERENCE_IDENTITY_MISMATCH',
            'benchmark_eligible': False,
            'request_expected_identities': copy.deepcopy(request['expected_identities']),
            'observation_actual_identities': copy.deepcopy(observation['identities']),
            'observation_original_identities': copy.deepcopy(observation['original_identities']),
            'completion_identities': copy.deepcopy(request['expected_identities']),
            'completion_reference': ref,
            'completion_provenance': {'raw_worker_prefix_unchanged': True, 'verified_remote': mirrored}}
        observation['application_timing_audit'] = {
            'measurement_complete': False, 'remote_archive_complete': True,
            'model_partition_complete': False,
            'errors': ['EXPECTED_CONTROLLED_REFERENCE_IDENTITY_MISMATCH']}
        self.assertTrue(controller._verified_reference_quarantine_for_local_trace('faults', request, observation))

        self.assertFalse(controller._verified_reference_quarantine_for_local_trace('stress', request, observation))
        wrong_case = copy.deepcopy(request); wrong_case['fault_case'] = 'input_corruption'
        self.assertFalse(controller._verified_reference_quarantine_for_local_trace('faults', wrong_case, observation))
        wrong_id = copy.deepcopy(observation); wrong_id['identities']['sql'] = 'f' * 64
        self.assertFalse(controller._verified_reference_quarantine_for_local_trace('faults', request, wrong_id))
        incomplete_get = copy.deepcopy(observation)
        incomplete_get['application_timing_quarantine']['completion_provenance']['verified_remote']['remote_verification']['verification'] = 'HEAD_ONLY'
        self.assertFalse(controller._verified_reference_quarantine_for_local_trace('faults', request, incomplete_get))
        altered_artifact = copy.deepcopy(observation)
        altered_artifact['application_timing_quarantine']['completion_provenance']['verified_remote']['sha256'] = '0' * 64
        self.assertFalse(controller._verified_reference_quarantine_for_local_trace('faults', request, altered_artifact))

    def test_any_pending_query_dispatch_blocks_auxiliary_and_readiness_before_source_or_query_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / 'evidence/raw'
            raw.mkdir(parents=True)
            (raw / 'calibration.jsonl').write_text(json.dumps({
                'record_type': 'DISPATCH', 'block': 'calibration', 'attempt_id': 'pending-cal', 'cell_id': 'CAL-1'
            }) + '\n')
            config = {'campaign_id': CAMPAIGN, 'blocks': {
                'calibration': {}, 'readiness': {}, 'auxiliary': {}, 'reserve': {}
            }}
            with patch.object(controller, 'verify_sources', side_effect=AssertionError('source or query work ran')):
                for target in ('auxiliary', 'readiness'):
                    with self.assertRaisesRegex(RuntimeError, 'UNRESOLVED_INVOCATION_REQUIRES_RECONCILIATION'):
                        controller.run_block(root, config, target)

    def test_query_guard_rejects_raw_ancestor_symlink_before_reading_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            protected = root / 'evidence/sealed-fixture'
            protected.mkdir(parents=True)
            (protected / 'calibration.jsonl').write_text(json.dumps({
                'record_type': 'DISPATCH', 'block': 'calibration',
                'attempt_id': 'protected', 'cell_id': 'CAL-1'
            }) + '\n')
            (root / 'evidence/raw').symlink_to(protected, target_is_directory=True)
            config = {'blocks': {'calibration': {}, 'reserve': {}}}
            with patch.object(controller, 'read_records',
                              side_effect=AssertionError('symlink target was read')):
                with self.assertRaisesRegex(RuntimeError, 'QUERY_LEDGER_SYMLINK_COMPONENT'):
                    controller.require_no_unresolved_query_dispatches(root, config)

    def test_query_guard_rejects_misplaced_settlement_block_or_cell(self):
        for settlement in (
            {'record_type': 'OUTCOME', 'block': 'readiness', 'cell_id': 'CAL-1',
             'attempt_id': 'attempt'},
            {'record_type': 'OUTCOME', 'block': 'calibration', 'cell_id': 'CAL-2',
             'attempt_id': 'attempt'},
        ):
            with self.subTest(settlement=settlement):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    raw = root / 'evidence/raw'
                    raw.mkdir(parents=True)
                    dispatch = {'record_type': 'DISPATCH', 'block': 'calibration',
                                'cell_id': 'CAL-1', 'attempt_id': 'attempt'}
                    (raw / 'calibration.jsonl').write_text(
                        json.dumps(dispatch) + '\n' + json.dumps(settlement) + '\n')
                    config = {'blocks': {'calibration': {}, 'reserve': {}}}
                    with self.assertRaisesRegex(RuntimeError, 'QUERY_LEDGER_(RECORD_INVALID|ORPHAN_OR_DUPLICATE_SETTLEMENT)'):
                        controller.require_no_unresolved_query_dispatches(root, config)

    def test_settled_pending_dispatch_allows_next_query_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / 'evidence/raw'
            raw.mkdir(parents=True)
            ledger = raw / 'calibration.jsonl'
            rows = [
                {'record_type': 'DISPATCH', 'block': 'calibration', 'attempt_id': 'settled-cal', 'cell_id': 'CAL-1'},
                {'record_type': 'OUTCOME', 'block': 'calibration', 'attempt_id': 'settled-cal', 'cell_id': 'CAL-1'},
            ]
            ledger.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            config = {'blocks': {'calibration': {}, 'readiness': {}, 'reserve': {}}}
            result = controller.require_no_unresolved_query_dispatches(root, config)
            self.assertEqual(result['scanned_blocks'], ['calibration', 'readiness'])
            self.assertEqual(result['unresolved'], {})

    def test_serial_query_guard_never_reads_reserve_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / 'evidence/raw'
            raw.mkdir(parents=True)
            sealed = root / 'evidence/sealed-reserve/reserve.jsonl'
            sealed.parent.mkdir(parents=True)
            sealed.write_text('DO NOT READ')
            config = {'blocks': {'calibration': {}, 'reserve': {}, 'readiness': {}}}
            real_read = controller.read_records
            seen = []
            def tracked(path):
                seen.append(Path(path))
                return real_read(path)
            with patch.object(controller, 'read_records', side_effect=tracked):
                result = controller.require_no_unresolved_query_dispatches(root, config)
            self.assertEqual(result['scanned_blocks'], ['calibration', 'readiness'])
            self.assertNotIn(sealed, seen)

    def test_target_campaign_always_resolves_current_generation_for_every_block(self):
        current = generation()
        with tempfile.TemporaryDirectory() as tmp:
            isolated_root = Path(tmp)
            with patch("deployment_generation.resolve_generation", return_value=current) as direct, \
                 patch.object(controller, "resolve_controller_generation",
                              side_effect=AssertionError("legacy cohort resolver used")):
                for block in ("readiness", "calibration", "faults", "confirmation", "reserve"):
                    got, bridge = controller.resolve_operation_generation(
                        isolated_root, {"campaign_id": CAMPAIGN}, Path("worker.zip"), purpose=block)
                    self.assertIs(got, current)
                    self.assertIsNone(bridge)
                self.assertEqual(direct.call_count, 5)

    def test_direct_legacy_resolver_entrypoint_cannot_bridge_target_campaign(self):
        current=generation()
        with patch("deployment_generation.resolve_generation",return_value=current) as direct:
            got,bridge=controller.resolve_controller_generation(
                ROOT,{"campaign_id":CAMPAIGN},Path("worker.zip"),purpose="calibration")
        self.assertIs(got,current)
        self.assertIsNone(bridge)
        direct.assert_called_once()

    def test_current_campaign_ignores_legacy_calibration_epoch_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"python").mkdir()
            (root/"python/calibration_epoch_binding.json").write_text("{}")
            self.assertFalse(controller.calibration_epoch_requested(root,"calibration",{"campaign_id":CAMPAIGN}))
            self.assertFalse(controller.calibration_epoch_view(root,{"campaign_id":CAMPAIGN},
                "calibration",[],[],generation=generation()))
            self.assertTrue(controller.calibration_epoch_requested(root,"calibration",{"campaign_id":"older"}))

    def test_generation_cohort_uses_current_resolver_when_not_given_override(self):
        current=generation()
        order=[{"cell_id":"Q3-sf2-m10240-n1","memory_mb":10240}]
        old_identity={"function_name":"old-generation-m10240","version":"2","package_sha256":"f"*64}
        records=[
            {"record_type":"DISPATCH","attempt_id":"old-attempt","cell_id":order[0]["cell_id"],
             "deployment_identity":old_identity},
            {"record_type":"OUTCOME","attempt_id":"old-attempt","cell_id":order[0]["cell_id"]},
        ]
        current_index={"functions":[{"memory_mb":10240,"function_name":current.function_prefix+"-m10240",
                                     "version":"3","package_sha256":current.worker_package_sha256}]}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/"evidence/build").mkdir(parents=True)
            (root/"evidence/build/manifest.json").write_text("{}")
            with patch.object(controller,"build_artifact_path",return_value=root/"worker.zip"), \
                 patch.object(controller,"resolve_operation_generation",return_value=(current,None)) as resolver, \
                 patch.object(controller,"resolve_controller_generation",side_effect=AssertionError("legacy cohort resolver used")), \
                 patch("deployment_generation.load_generation_index",return_value=current_index):
                result=controller.deployment_generation_cohort(root,{"campaign_id":CAMPAIGN,
                    "platform_capture":{"mode":"cloudwatch_only"}}, "readiness",order,records)
            resolver.assert_called_once()
            self.assertEqual(result["current_attempt_ids"],set())
            self.assertEqual(result["historical_attempt_ids"],["old-attempt"])

    def test_other_campaign_keeps_existing_resolver(self):
        with patch.object(controller, "resolve_controller_generation",
                          return_value=("legacy-compatible-generation", {"bridge": True})) as resolver:
            got = controller.resolve_operation_generation(
                ROOT, {"campaign_id": "older-campaign"}, Path("worker.zip"), purpose="readiness")
        self.assertEqual(got, ("legacy-compatible-generation", {"bridge": True}))
        resolver.assert_called_once()

    def test_selector_is_required_and_must_never_claim_campaign_admission(self):
        config = {"campaign_id": CAMPAIGN}
        module = sys.modules.get("current_generation_archive_auditor")
        if module is None:
            import current_generation_archive_auditor as module
        with patch.object(module, "select_audit_mode", return_value=local_selection()):
            self.assertEqual(controller.select_current_generation_auditor_mode(ROOT, config, "readiness"),
                             local_selection())
        bad = local_selection()
        bad["campaign_admission"] = True
        with patch.object(module, "select_audit_mode", return_value=bad):
            with self.assertRaisesRegex(RuntimeError, "SELECTION_INVALID"):
                controller.select_current_generation_auditor_mode(ROOT, config, "readiness")

    def test_local_bootstrap_does_not_construct_legacy_or_remote_client(self):
        with patch.object(controller, "select_current_generation_auditor_mode",
                          return_value=local_selection()),              patch.object(controller, "load_archive_auditor_policy",
                          side_effect=AssertionError("legacy policy used")),              patch.object(controller, "create_activated_current_generation_archive_auditor_client",
                          side_effect=AssertionError("remote client constructed")):
            result = controller.create_archive_auditor_client(
                ROOT, {"campaign_id": CAMPAIGN}, object(), "readiness")
        self.assertIsNone(result)

    def test_activated_remote_path_uses_new_builder_without_legacy_bridge(self):
        selected = remote_selection()
        with patch.object(controller, "select_current_generation_auditor_mode",
                          return_value=selected),              patch.object(controller, "create_activated_current_generation_archive_auditor_client",
                          return_value="activated-client") as builder,              patch.object(controller, "load_archive_auditor_policy",
                          side_effect=AssertionError("legacy policy or bridge used")):
            result = controller.create_archive_auditor_client(
                ROOT, {"campaign_id": CAMPAIGN}, object(), "readiness")
        self.assertEqual(result, "activated-client")
        builder.assert_called_once()

    def test_activated_client_extracts_inner_binding_from_actual_wrapper_with_fake_clients(self):
        from archive_auditor_session import validate_auditor_binding
        binding_path = ROOT / "python/archive_auditor_binding.json"
        wrapper_raw = binding_path.read_bytes()
        wrapper = json.loads(wrapper_raw)
        binding = validate_auditor_binding(wrapper["binding"])
        binding_sha = hashlib.sha256(wrapper_raw).hexdigest()
        live = {"function_arn":binding["function_arn"],"version":binding["version"],
                "code_sha256":binding["code_sha256"],"session_config_sha256":binding["session_config_sha256"],
                "runtime":binding["runtime"],"handler":binding["handler"],"role_arn":binding["role_arn"],
                "memory_mb":binding["memory_mb"],"timeout_seconds":binding["timeout_seconds"]}
        class FakeLambda:
            def get_function_configuration(self, **kwargs):
                return {"FunctionArn":binding["function_arn"]}
        class FakeSession:
            def client(self, service, **kwargs):
                return FakeLambda() if service == "lambda" else object()
        selection={"mode":"REMOTE_SESSION","campaign_admission":False,
                   "auditor_binding":binding,"auditor_binding_sha256":binding_sha,
                   "live_configuration_verified":live}
        config={"aws":{"region":binding["region"],"bucket":binding["bucket"],
                       "account":binding["function_arn"].split(":")[4]}}
        module=__import__("archive_auditor_session")
        with patch("auditor_transport.configure_auditor_keepalive", side_effect=lambda client: client) as transport, \
             patch.object(module,"verify_published_lambda_config",return_value=live), \
             patch.object(module,"existing_admission_terminal_callback",return_value="terminal"), \
             patch.object(module,"SessionClient",return_value="activated") as client_factory:
            result=controller.create_activated_current_generation_archive_auditor_client(
                ROOT,config,FakeSession(),"readiness",selection)
        self.assertEqual(result,"activated")
        transport.assert_called_once()
        client_factory.assert_called_once()
        self.assertEqual(client_factory.call_args.args[3],binding)

    def test_dispatch_rechecks_static_selector_and_bootstrap_scope(self):
        selected = local_selection()
        with patch.object(controller, "select_current_generation_auditor_mode",
                          return_value=selected):
            result = controller.assert_current_generation_auditor_selection(
                ROOT, {"campaign_id": CAMPAIGN}, "readiness",
                {"cell_id": selected["cell_id"]}, generation(), "5" * 64, selected)
        self.assertEqual(result, selected)
        with patch.object(controller, "select_current_generation_auditor_mode",
                          return_value=selected):
            with self.assertRaisesRegex(RuntimeError, "BOOTSTRAP_SCOPE_OR_CAP"):
                controller.assert_current_generation_auditor_selection(
                    ROOT, {"campaign_id": CAMPAIGN}, "readiness",
                    {"cell_id": "Q9-sf2-m10240-n1"}, generation(), "5" * 64, selected)

    def test_dispatch_rejects_generation_or_activation_change(self):
        selected = remote_selection()
        changed = remote_selection()
        changed["activation_sha256"] = "8" * 64
        with patch.object(controller, "select_current_generation_auditor_mode",
                          return_value=changed):
            with self.assertRaisesRegex(RuntimeError, "ACTIVATION_CHANGED"):
                controller.assert_current_generation_auditor_selection(
                    ROOT, {"campaign_id": CAMPAIGN}, "readiness",
                    {"cell_id": "Q3-sf2-m10240-n1"}, generation(), "5" * 64, selected)
        with patch.object(controller, "select_current_generation_auditor_mode",
                          return_value=selected):
            with self.assertRaisesRegex(RuntimeError, "SELECTION_CHANGED"):
                controller.assert_current_generation_auditor_selection(
                    ROOT, {"campaign_id": CAMPAIGN}, "readiness",
                    {"cell_id": "Q3-sf2-m10240-n1"}, generation(), "9" * 64, selected)

    def test_deploy_uses_current_generation_index_for_target_campaign(self):
        class ResourceNotFound(Exception):
            pass
        class FakeClient:
            class exceptions:
                ResourceNotFoundException = ResourceNotFound
            def __init__(self):
                self.created = []
            def get_function_configuration(self, FunctionName, Qualifier=None):
                if Qualifier is None:
                    raise ResourceNotFound()
                return {"FunctionName": FunctionName, "Version": Qualifier}
            def create_function(self, **kwargs):
                self.created.append(kwargs)
                return {"Version": "3"}
            def get_waiter(self, name):
                return SimpleNamespace(wait=lambda **kwargs: None)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); package=root/"worker.zip"; package.write_bytes(b"worker")
            gen=generation(); gen.directory=root/"generation"
            client=FakeClient(); index_path=root/"generation/index.json"
            config={"campaign_id":CAMPAIGN,"matrix":{"memory_mb":[10240]},
                    "aws":{"account":"123456789012","region":"us-west-1"},
                    "platform_capture":{"mode":"cloudwatch_only"}}
            with patch.object(controller,"verify_sources",return_value=gen.source_freeze_sha256), \
                 patch.object(controller,"build_artifact_path",return_value=package), \
                 patch.object(controller,"digest",return_value=gen.worker_package_sha256), \
                 patch.object(controller,"resolve_operation_generation",return_value=(gen,None)) as resolver, \
                 patch.object(controller,"resolve_controller_generation",side_effect=AssertionError("legacy bridge used")), \
                 patch("deployment_generation.generation_index_path",return_value=index_path), \
                 patch("deployment_generation.validate_generation_index"), \
                 patch.object(controller,"session_clients",return_value=(None,client,None,{"Account":"123456789012"})), \
                 patch.object(controller,"function_config",return_value={"FunctionName":gen.function_prefix+"-m10240"}), \
                 patch.object(controller,"validate_function"), \
                 patch.object(controller,"atomic_create_json"):
                result=controller.deploy(root,config)
            resolver.assert_called_once_with(root,config,package,None,purpose=None)
            self.assertEqual(result["functions"],1)
            self.assertEqual(result["artifact_paths"],[index_path])
            self.assertEqual(client.created[0]["FunctionName"],gen.function_prefix+"-m10240")

    def test_cleanup_uses_only_current_generation_index_and_owned_resource(self):
        class ResourceNotFound(Exception):
            pass
        class FakeClient:
            class exceptions:
                ResourceNotFoundException = ResourceNotFound
            def __init__(self):
                self.present=True
                self.deleted=[]
            def get_function_configuration(self, FunctionName):
                if not self.present:
                    raise ResourceNotFound()
                return {"FunctionArn":"arn:aws:lambda:us-west-1:123456789012:function:"+FunctionName}
            def list_tags(self, Resource):
                return {"Tags":{"campaign":CAMPAIGN,"source_freeze":gen.source_freeze_sha256}}
            def delete_function(self, FunctionName):
                self.deleted.append(FunctionName); self.present=False
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); package=root/"worker.zip"; package.write_bytes(b"worker")
            gen=generation(); client=FakeClient()
            row={"function_name":gen.function_prefix+"-m10240","version":"3","memory_mb":10240,
                 "package_sha256":gen.worker_package_sha256,"telemetry_layer_arn":None,
                 "telemetry_layer_sha256":None,"source_freeze_sha256":gen.source_freeze_sha256}
            deployment={"functions":[row],"telemetry_layer":None}
            config={"campaign_id":CAMPAIGN,"matrix":{"memory_mb":[10240]},
                    "aws":{"account":"123456789012","region":"us-west-1"},
                    "platform_capture":{"mode":"cloudwatch_only"}}
            with patch.object(controller,"build_artifact_path",return_value=package), \
                 patch.object(controller,"resolve_operation_generation",return_value=(gen,None)) as resolver, \
                 patch.object(controller,"resolve_controller_generation",side_effect=AssertionError("legacy bridge used")), \
                 patch("deployment_generation.load_generation_index",return_value=deployment), \
                 patch.object(controller,"session_clients",return_value=(None,client,None,None)), \
                 patch.object(controller,"function_config",return_value={"FunctionName":row["function_name"]}), \
                 patch.object(controller,"validate_function"), \
                 patch.object(controller,"atomic_create_json"):
                result=controller.cleanup(root,config)
            resolver.assert_called_once_with(root,config,package,None,purpose="cleanup")
            self.assertEqual(client.deleted,[row["function_name"]])
            self.assertEqual(result["status"],"DEDICATED_FUNCTIONS_REMOVED_ARCHIVE_RETAINED")

    def test_archive_source_paths_include_only_exact_policy_pinned_admission_source(self):
        from archive import source_paths
        expected_rel = "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "python").mkdir()
            admission = root / expected_rel
            admission.parent.mkdir(parents=True)
            payload = b"def admit(): return True\n"
            admission.write_bytes(payload)
            unrelated = root / "evidence/qualification/unrelated/ignored.py"
            unrelated.parent.mkdir(parents=True)
            unrelated.write_text("raise RuntimeError('must not be included')\n")
            policy = {"auditor_admission": {"path": expected_rel,
                       "sha256": hashlib.sha256(payload).hexdigest()}}
            (root / "python/current_generation_archive_auditor_policy.json").write_text(
                json.dumps(policy, sort_keys=True))
            sources = {path.resolve() for path in source_paths(root)}
            self.assertIn(admission.resolve(), sources)
            self.assertNotIn(unrelated.resolve(), sources)

    def test_archive_source_paths_reject_changed_admission_source_bytes(self):
        from archive import source_paths
        expected_rel = "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "python").mkdir()
            admission = root / expected_rel
            admission.parent.mkdir(parents=True)
            admission.write_text("def admit(): return True\n")
            (root / "python/current_generation_archive_auditor_policy.json").write_text(
                json.dumps({"auditor_admission": {"path": expected_rel, "sha256": "0" * 64}}))
            with self.assertRaisesRegex(ValueError, "CURRENT_AUDITOR_ADMISSION_SOURCE_HASH_MISMATCH"):
                source_paths(root)

    def test_only_expected_bootstrap_terminal_codes_become_wait_statuses(self):
        self.assertEqual(controller.current_generation_auditor_bootstrap_stop(
            RuntimeError("BOOTSTRAP_SEED_COMPLETE_WAIT_FOR_ROOT_ACTIVATION")),
            "WAITING_FOR_ROOT_AUDITOR_ACTIVATION")
        self.assertEqual(controller.current_generation_auditor_bootstrap_stop(
            RuntimeError("BOOTSTRAP_ATTEMPTS_EXHAUSTED_NO_SEED")),
            "BOOTSTRAP_ATTEMPTS_EXHAUSTED_NO_SEED")
        self.assertIsNone(controller.current_generation_auditor_bootstrap_stop(
            RuntimeError("STATIC_POLICY_NOT_ROOT_REVIEWED")))


if __name__ == "__main__":
    unittest.main()
