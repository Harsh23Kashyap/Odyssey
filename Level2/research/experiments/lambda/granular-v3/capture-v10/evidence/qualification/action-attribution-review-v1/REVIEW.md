# Independent review: bounded-readiness V5 action attribution

Read-only evidence review. Historical receipts and V5 source remain unchanged. No AWS calls, reserve access or active/gate edits.

## Finding

V5 `_invoke`, lines 841–884, snapshots the global `evidence/actions` directory before/after the subprocess, then requires every newly observed action terminal to be successful. Directory creation within a time window is not a parent/child relationship. Authorized parallel local engineering can therefore stop a successful readiness command.

Actual run `ea09523e-4515-4d83-8f09-76bb4e90c684` demonstrates this: the readiness CLI exited 0 and its direct stdout identifies action `e298342dfa54451abd94fcb9be0fb6a9`, operation `readiness`, status SUCCEEDED, result 28 completed cells. Its DNS wrapper action `9aaaa0030d4a4b5bbce931211de3a535` also succeeded. Concurrent action `82879933c2af422781f552d4b7765fb7` is an unrelated `engineering-command` running the stress-driver unittest suite and failed. V5 included it in the readiness command's `actions` field, then stopped with `CLI_ACTION_RECEIPT_NOT_SUCCESSFUL:readiness-cli`.

This is a supervisor attribution failure, not evidence that the successful readiness child failed. Preserve that historical stop; a successor may record a corrected interpretation from immutable evidence rather than rewrite it or rerun completed cells.

## Minimal robust successor behavior

1. Continue capturing all newly observed action identities, hashes and statuses. Call non-attributed entries `concurrent_actions`; their failure or missing terminal is preserved without gating this command.
2. Parse the complete stdout as a bounded stream of JSON values with `JSONDecoder.raw_decode` and whitespace-only separators. The actual output contains two JSON objects: campaign child envelope followed by DNS wrapper receipt. Do not regex the first action ID or ignore arbitrary malformed trailing text. Reject duplicate, ambiguous or unexpected action envelopes.
3. Identify the DNS wrapper using its stdout receipt, then validate its on-disk started/terminal receipts independently: fresh action ID not in the before set; exact operation `run-local-entrypoint-with-bounded-dns-retries`; root/cwd and exact normalized argv including the unique expected DNS-log path, target and arguments; expected adapter/target input SHA-256; terminal SUCCEEDED/exit 0; matching IDs and operation; emitted wrapper receipt equals the canonical on-disk terminal fields/bytes as appropriate. Its result must name the expected target/hash/log and normal completion.
4. For a campaign target require exactly one direct child envelope. Validate action ID as a safe single path component (32 lowercase hex), fresh and absent before, regular non-symlink receipts under the action root; started/terminal IDs and operation equal the expected command; exact normalized campaign argv/root/arguments; expected target source hash in receipt inputs; recorded times lie within the command interval; terminal SUCCEEDED/exit 0; stdout status and result match that terminal. The stdout ID alone is not authority.
5. For the evidence-only local auditor target, require the verified wrapper and validate its declared direct output shape, but do not invent a campaign child. The auditor's own output is not an `action_id` envelope. Treat any unexpected action-shaped stdout as a mismatch. The exact target/argv/log bindings distinguish it from an unrelated process.
6. Gate on the command exit, verified DNS wrapper and verified actual child (when required), plus unchanged code-pin/ledger/attempt/qualification checks. Never replace this with “at least one successful new receipt.”
7. Keep actual-child failure, missing child terminal, malformed/forged stdout, replayed pre-existing action ID, operation mismatch, argv mismatch, source mismatch and receipt-ID mismatch fail closed. Do not alter scientific/campaign admission checks.

Normalization must be narrow: resolve only known interpreter/target/root/log path positions. Do not discard arbitrary flags, reorder argument values or normalize away a different root, limit or command. Bind the specific wrapper's full stdout receipt to its disk terminal; an arbitrary second process's matching operation is insufficient.

## Required test cases

| Case | Required outcome |
|---|---|
| Actual successful child and wrapper; unrelated failed engineering receipt | Pass child attribution; retain concurrent failure identity/status/hash |
| Actual successful child and wrapper; unrelated started-only receipt | Pass; retain concurrent MISSING_TERMINAL |
| Actual child failed despite unrelated success | Fail |
| Actual child has no terminal | Fail |
| Stdout names an old successful action from before snapshot | Fail |
| Stdout names absent receipt or receipt ID differs from directory/envelope | Fail |
| Child operation differs from expected readiness/stress/etc. | Fail |
| Same operation but argv/root/limit differs | Fail |
| Child stdout status/result differs from disk terminal | Fail |
| Wrapper stdout altered, wrapper receipt missing/failed, wrong log/target/hash | Fail |
| Multiple child envelopes, duplicate JSON keys/IDs, invalid trailing bytes | Fail |
| Local auditor has no campaign action; valid wrapper and expected output | Pass |
| Local auditor claims an unexpected campaign-child envelope | Fail |
| Exact historical ea095 stdout plus the six historical new-action identities | Attribute e298 + 9aaaa only; classify 828799 and other engineering actions concurrent |

These are review requirements, not claims that the successor tests already ran. The implementation agent owns V6 and test execution. After it is ready, independently inspect the final code and actual test receipts, especially exact stdout/terminal binding and caller-specific expected-operation mapping.

## Evidence identities

`review-input-identities.json` records absolute source/receipt paths, byte lengths and SHA-256 values read during this review. `stdout-envelope-identities.json` records the two actual parsed envelopes without copying large source-input arrays. The V5 supervisor's historical failed terminal remains primary evidence of the old behavior.
