# Root-only local promotion transaction

`promote.py` does not deploy, invoke Lambda, issue gates or mark the campaign complete. It prepares a finite static policy candidate and installs only the exact source bytes covered by the pinned final bounded source review. Root must independently review and execute the tool.

From capture-v10:

```sh
python3 -B python/record_command.py --why 'Validate the local promotion transaction and exact resume behavior.' -- python3 -B evidence/qualification/calibration-epoch-promotion-v1/test_promote.py
python3 -B python/record_command.py --why 'Prepare the exact reviewed finite static policy without installing source.' -- python3 -B evidence/qualification/calibration-epoch-promotion-v1/promote.py --root . --prepare
python3 -B python/record_command.py --why 'Check reviewed inventories, reproducible policy, exact original active files and absent new modules before local promotion.' -- python3 -B evidence/qualification/calibration-epoch-promotion-v1/promote.py --root . --dry-run
```

Only root executes the next explicit command after reviewing the prepared policy and dry-run:

```sh
python3 -B python/record_command.py --why 'Install only exact reviewed calibration epoch Python sources and static policy; no cloud admission.' -- python3 -B evidence/qualification/calibration-epoch-promotion-v1/promote.py --root . --install
```

The tool checks the exact final review hash, all three review-bound inventories, the separately pinned platform inventory, and every inventoried file. It recomputes the policy through the frozen issuer and original compatibility receipt, checks previous index/freeze/build identities, and compares the full candidate bytes. It cannot embed hashes of future intent, deployment or epoch artifacts in the static source policy.

Dry-run requires all four active original files to match their recorded originals exactly. The two new modules and static binding must be absent. Install takes the normal campaign lock, preserves original beforeimages, fsyncs a durable exact intent before any active write, and writes the two modules before replacing four original sources. The activation policy is installed last. Source replacements use fsynced files, atomic replace and directory fsync. A deterministic, intent-bound temporary file can be resumed only if its bytes match the expected afterimage.

An interrupted install is resumed by the same `--install` command. It accepts only exact before/after images authorized by that intent, verifies preserved beforeimages and original reviewed sources again, and rejects any foreign bytes. It never resets source, deletes failures, rewrites gates or silently rolls back. An exact immutable completion receipt records every installed identity. Completed reruns verify the same result.

Four unit tests passed using isolated temporary roots: help/no writes, exact state recognition, interruption with durable intent/beforeimages and successful resume, and rejection of changed active bytes. A read-only real-source check verified the final review and all four inventories (27 files). No real preparation or installation was performed by the implementation agent. Normal source verification/freeze/build reuse validation and new generation admission remain separate required steps after root promotion.
