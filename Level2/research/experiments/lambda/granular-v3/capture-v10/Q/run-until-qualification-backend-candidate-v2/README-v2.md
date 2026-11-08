# Isolated campaign source candidate v2: historical platform-stress alias

Status: `ISOLATED_SOURCE_CANDIDATE_NOT_INSTALLED_NOT_GATE_EVIDENCE`.

This successor preserves v1 and addresses its review findings. It starts from the frozen CAP `python/campaign.py` source and archived object, both 110,982 bytes with SHA-256 `3e65a33fa6f0d8795ae8c1909d1ae5764afbf10bd3c1061edb3b671f59a9ba7a`. Exact candidate edits are in `campaign.diff`.

The candidate factors the original historical/current stress proof block into `_platform_stress_evidence`. It requires the current ordinary `stress` gate first and returns explicit named fields, including `stress_module_ref`, receipt and gate refs, accounting, and mode. `qualification_platform_evidence` calls this same helper and retains all current gate checks and subsequent fault-accounting validation.

For the cumulative `run --until qualification` alias, the exact historical platform-stress sentinel is recognized before invoking the redundant `platform --block stress` child. The same strict helper validates the historical proof; on failure, execution stops before the next child. Other sentinel mismatches keep the original child plus `require_gate` path. All other gates remain strict, direct platform commands use the byte-identical original `dispatch` function, and final qualification remains required. The old platform-stress gate is never rewritten or promoted.

Validation receipt `validation-v2.json` records 11 passing tests in maintenance action `ef3c2f8f2d0b4459ba7b00b44de6d58b`. Tests include exact AST equivalence of the factored proof block, complete qualification return paths for historical and current stress proof, the live read-only historical proof (14 accepted / 4 expected failures / 18 historical exclusions, gate ineligible and unwritten), alias historical pre-child skip, rejection before later children, ordinary current-stress routing, non-stress gate blocking, direct dispatch equivalence, and unchanged frozen source pins. No actual campaign child, AWS/network call, worker dispatch, reserve access, or core mutation was performed.

This candidate does not bypass or resolve the separately reported platform-calibration index issue. It is a code-review candidate only; integration into the controller transition, source-closure capture, new freeze identity, and qualification remain required before installation. Prior v1 remains preserved with its regression finding and is superseded by this candidate.
