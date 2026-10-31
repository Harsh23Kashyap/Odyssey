# One-call subject proposal builder

Source-only preparation. This packet has not been run against the actual epoch and contains no actual subject, approval, ACK or gate. It does not invoke AWS. Root must first finish the actual epoch admission, current platform gates and operator-mapping gate, independently review this builder, and then execute it.

Future root command from capture-v10:

    python3 -B evidence/qualification/calibration-one-call-subject-builder-v2/prepare_subject.py --root . --output evidence/qualification/calibration-one-call-subjects/actual-epoch-call-1.json --write

The output is created exclusively and cannot replace an existing subject. Omitting --write returns a read-only proposal only after the same actual prerequisites pass. A generated UUID identifies the proposed transaction; --run-id allows an explicitly selected 32-character lowercase hex identifier. No command executes the resume runner or prepares its approval.

The builder pins runner SHA 1550a30b893a640baea0f9c175ad6bcf84f26c390ebe4508b234a6c0f21f9096. Before proposal construction it requires the current source/build generation's actual calibration-epoch.json and all ordinary local/source/build/forecast/input/reference/deploy/readiness/stress/platform gate files. It also requires operator-mapping, binds that exact gate file and actual receipt in context_refs, and invokes its real native validator. An older generation or missing platform/operator gate cannot be replaced with a success marker.

It runs under the genuine native campaign lock and the exact pinned v2 reserve guard. Existing reserve ledgers are refused using absence/symlink metadata; content access is blocked. No reserve contents are read. It checks the unchanged old stop against the recipe's original stop hash and refuses a live acknowledgement or unfinished prior transaction.

Native state is captured once by compiling the pinned runner's native_preflight function with only its final expected-state comparison deferred: all preceding normal gate/source/epoch/pending/current-fatal/budget callbacks remain structurally identical, and its return becomes (cfg,state). The proposal has no expected state hash until this capture returns. AST assertions reject an unexpected terminal comparison/return; a regression test verifies every preceding statement is identical. This avoids running a full native source scan once to derive the expected hash and then a second time merely to construct the same proposal. The unchanged resume runner performs the original comparison again at actual execution after independent review.

The proposal binds actual generation, epoch/equivalence/native-action/index refs, source/build/config refs, exact gate files/receipts, unchanged stop, pinned recipe/runner, exactly calibration --limit 1, and the canonical native state hash. All collected bytes and stop are checked again after validation. It contains no approval fields. A genuine separate future review must bind the resulting subject hash before the resume runner can be used.

Seven source-only tests pass using isolated synthetic epoch/gate files and no SDK. Coverage includes exact operator gate+receipt refs, refusal of missing epoch/operator evidence, proposal state/command hashing without ACK/approval, AST preservation of native preflight checks, changed runner refusal and protected reference rejection. --help passes without loading native/cloud clients.

    python3 -B -m unittest discover -s evidence/qualification/calibration-one-call-subject-builder-v2 -p 'test_*.py' -v

Version 2 corrects the version 1 lexical output-containment gap. It rejects every `..` component before native imports or lock creation, checks each existing ancestor for symlinks, enforces resolved containment in the exact subject namespace, and repeats validation immediately before exclusive creation. Version 1 remains historical and must not be used for subject creation. Traversal and symlink regression tests verify no outside file/directory is created.
