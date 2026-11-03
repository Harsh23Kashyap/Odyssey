# Failed trace-cap output preservation

This source-only route inventories exactly failure-trace_cap-run001-output after its captured run failed. It preserves that terminal as FAILED_FAIL_CLOSED_DIAGNOSTIC; it does not label the workload passed or change the captured output.

The prepared manifest records the successful host launch-reviewed.sh action separately from the failed guest and container exits. It requires guest/container exit code 1, GUEST_RUN_FAILED, a copied output receipt, a failed one-scenario matrix, a failed runner receipt, TRACE_CAP, the recorded error, one report-bound partial round, and the actual teardown state. The captured worker_teardown_complete=false remains explicit.

The selected scope is fixed to direct uploaded-object .body files plus the pinned helper binary, supplemental probe, report-equal evidence.json, and exact partial-round derivative. All source members are rehashed against artifact-hashes.tsv; the four companion members are checked against their pinned content contract.

Run the preparer only to create a manifest requiring independent root review:

    python3 python/record_command.py --why 'Prepare FAILED trace-cap inventory' -- \
      python3 evidence/qualification/warm-failed-output-preservation-v1/prepare_failed.py \
      --prepare-failed-trace-cap \
      --host-action bafc8e83ceb94b049970834b0a35a4ab \
      --fixture-sha256 41e21801d4f65c1dca8d02bb41ddf17007ce5bbafdcaeb6a76bd748e99e7b444

root-review.json is intentionally not created by the preparer. A separate reviewer must authorize the exact payload returned by review_payload(); verify_reviewed_inventory() rechecks the full source and failure terminal against that review. The preparer has no archive or deletion behavior and reports archive_created=false, cloud_called=false, and main_admission=false.

test_prepare_failed.py uses small synthetic files only. It checks failed-terminal preservation, root-review binding, exact content and hash validation, and rejection of pass-shaped or altered failure evidence.

## Reviewed archive route

`preserve_failed.py` is the separate archive stage. It requires the exact manifest and independently authored `root-review.json`, and calls `verify_reviewed_inventory()` again before any S3 operation. The archive writer uses the existing bounded multipart stream and then performs a single full GET that decodes every tar member, checks each member SHA/length, and checks the complete compressed archive SHA/length. Its archive receipt keeps `terminal_classification=FAILED_FAIL_CLOSED_DIAGNOSTIC`, `workload_passed=false`, and `reclaim_authorized=false`; archive integrity does not convert the workload failure into a pass.

No local source offload or deletion is implemented. Execution requires the explicit `--execute-reviewed` flag. Until a separate authorized action, the source output remains in place.

Tiny fake archive tests exercise full GET/member proof, failed-terminal labeling, and review/pass-terminal rejection:

    python3 -B -m unittest discover -s evidence/qualification/warm-failed-output-preservation-v1 -p 'test_preserve_failed.py'
