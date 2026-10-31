# Final-context gate renewal

This is a candidate runbook and root-only offline input rebinder. No apply or AWS call was performed during preparation. It pins final source4e8948db..., build227b0c33..., issued canonicaldc4f6dba..., actual separate source review45d9a66a..., exact managed Python/config files, both immutable remote-input indexes, all 32 original full-read receipts, and the old gate terminal identities. The old source snapshots are checked when their live source paths now contain new bytes.

Read-only native preflight:

```sh
python3 -B python/record_command.py --why 'Inspect final source/build/issued qualification and original input proofs, zero-work states and identical operator mapping without AWS or gate writes.' -- python3 -B evidence/qualification/calibration-epoch-gate-renewal-v1/renew.py --states --operator
```

Observed actual preflight passed all native archived input validators for 32 files/6,932,308,562 bytes and 32 HEAD locators. It verified the five original changed source inputs through immutable original action snapshots for each input gate. It reproduced the saved 40-observation operator mapping exactly. State replay used the original stored platform cohort IDs: readiness41 terminals/40 cells complete, exact excluded archive-only exception preserved; stress18 terminals/14 complete+two proven resource-infeasible cells. Neither could dispatch. This state replay is intentionally not a replacement for native generation-cohort derivation at actual run time.

Root path, in this order:

1. Use the normal `python3 -B python/campaign.py forecast`. It refreshes public pricing via HEAD/GET and records actual output/history. No query invocation occurs. The normal CLI may skip it only if the current gate is genuinely valid; prior-context source hashes presently invalidate it.
2. After independent review, apply the offline input rebind below. Both prior input pointers must still equal their pinned identities. The tool performs actual native archived validators in run_action callbacks, invokes mark_gate with history retention and requires both resulting gates. It cannot turn a literal stored success result into a new gate.
3. Prepare and validate the actual generation creation intent with the previously reviewed issuer; actual new freeze/build/local gates are prerequisites.
4. Run fresh deployment **before renewing any ordinary deploy gate**:

   `python3 -B python/campaign.py deploy --deployment-purpose calibration`

   This avoids the generic CLI's shared deploy-gate cache returning ALREADY_COMPLETED against the old generation. Normal launch preconditions require current forecast/input/build/qualification; they do not require readiness or stress before creation. Normal deployment marks the new deploy gate and creates no query measurements.
5. Renew readiness and stress through the normal native run_block path, preserving their original byte-identical runtime cohort. Their verified native states require zero query attempts. A reviewed root zero-work wrapper should additionally make execute_attempt fail before durable DISPATCH if unexpectedly called, compare query/session ledger hashes before and after, and require new_attempts==0. SessionClient construction and close are lazy/no-invoke; normal configuration/cache checks still make AWS reads. Do not mark a gate from this inspector's stored cohort replay.
6. Use normal `platform --block readiness` and `platform --block stress`, performing AWS reads and rejoining native raw platform evidence without worker/auditor invocation. A fully offline alternative needs a separately reviewed raw-page/object replay; stored flags alone are insufficient. Native mark_gate requires matching actual current block_ledger_binding and a terminal full grid.
7. Use normal `operator-mapping` after readiness is current. This exports native existing observations and revalidates operator extraction. It makes no query call; the immutable output can be reused only when the actual recomputed bytes match. A different output is a conflict, not permission to overwrite.

Only root runs the reviewed input apply:

```sh
python3 -B python/record_command.py --why 'Rebind unchanged original input full-read and HEAD evidence to final reviewed epoch context using native offline validators; no fresh transfer or measurement.' -- python3 -B evidence/qualification/calibration-epoch-gate-renewal-v1/renew.py --apply-inputs --review <actual relative review JSON>
```

The actual review must have status BOUNDED_GO_FOR_CALIBRATION_EPOCH_INPUT_GATE_REBIND_NOT_CLOUD_ADMISSION and bind exact pins_ref and tool_ref (relative path, bytes, SHA-256). This packet creates no review. Apply takes the campaign lock, refuses an active resume acknowledgment, verifies original current input gate pointers, performs both real actions, keeps old gate-pointer history and original terminals, and checks new gates. It neither calls AWS nor admits a main campaign. Apply is a bounded one-shot pair; after any changed pointer or partial apply, preserve the evidence and review that exact state rather than retrying blindly.

Existing V7 input and historical deployment-refresh tools have hard-coded old source/build/canonical/index pins. They must not be run unchanged for this final context. The normal `inputs` and `input-heads` commands perform new AWS transfer/HEAD operations; this rebinder explicitly validates prior evidence instead and states that no fresh observation occurred.
