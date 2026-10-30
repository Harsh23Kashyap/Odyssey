# Source verification dedup peer review v1

## Scope and evidence

Read-only review of `evidence/qualification/source-verification-dedup-v1`.
No source, verifier, comparison, approval, or campaign files were edited. No
install, AWS call, SDK operation, real closure verification, or closure timing
rerun was performed.

The verifier SHA-256 matches its requested pin:
`242e3c741ffd33a4b9b080d3322074d850d337e48fbb49a492f71370c70c63dd`.
The current `python/archive.py`, `python/campaign.py`, and `python/actions.py`
hashes match `source-pins.json`. An in-memory AST/source check found exactly one
discarded-artifact seam and one import seam. Replacing those seams changes only
the artifact-list construction in private `source_identity` and the local
binding of `source_identity` inside private `verify_sources`.

Focused offline tests ran under standard action receipt
`evidence/actions/21547b1e7a8f4a3799146b63714695cd/terminal.json` with
`PYTHONDONTWRITEBYTECODE=1` and `-B`: **9 passed**. The receipt records the
verifier, test, source-pin, and pinned production-source hashes, plus stdout,
stderr, and command exit artifacts. The tests use synthetic fixtures and call
the real pinned constructor only; they do not verify the actual source closure.

## Source transformation review

The original `verify_sources` behavior is preserved around the one removed
computation:

- The private `source_identity` still calls `source_paths` first and retains
  the pending-approval state calculation. The candidate only omits the
  `identity.artifacts` comprehension whose result is discarded by
  `verify_sources`.
- `verify_sources` still compares pending-approval references, independently
  enumerates `source_paths` a second time, and requires exact inventory-set
  equality with the freeze rows.
- `source_paths` is unchanged, so its build-toolchain artifact hash checks,
  approval path containment and hashes, campaign-specific source inclusion,
  inventory exclusions, and pending-approval handling remain active.
- For each frozen row, the existing loop still calls `contained` for both
  current and archived paths, checks both file sizes, and hashes both byte
  streams against the frozen SHA. `contained` rejects symlink ancestors and
  escapes. The return remains `digest(source)`, the freeze file SHA.
- The constructor checks pinned whole-file hashes and module paths before
  constructing a callable. It creates a private function from source text using
  copied namespaces; it does not patch original modules or cache results.

The tests exercise stable-fixture outcome equivalence; current and archived
same-size mutations; added/deleted files and symlinks; missing or wrong-size
archives and escaping paths; missing/changed pending approvals; toolchain
failure; malformed freeze state; repeat-call mutation; source-seam refusal; and
the pinned constructor's refusal of a foreign module. The read-count test shows
two inventory enumerations remain and current-source reads drop from two to one
per file, while archived reads remain one.

## Review risks for future integration

1. **All aliases must be bound.** `campaign.py` imports `verify_sources` at
   module load. `controller.py` imports it at module load and also imports it
   locally. Replacing `archive.verify_sources` alone will not change these
   already-bound aliases. Any future integration needs an explicit inventory
   of call sites and must test each real caller.
2. **Avoid a process-global hook where possible.** There is no hook in this
   staged package. If a temporary runtime binding is chosen, patch every
   intended alias under a narrow lock and restore each exact previous object in
   `finally`, including exceptions and nested invocation paths. Global monkey
   patching can affect concurrent verification. Explicit callable injection is
   easier to reason about.
3. **Origin validation is useful but not a complete runtime identity proof.**
   Module source paths and hashes are pinned. However, module path checking
   resolves `module.__file__` before comparing and checks symlink status on the
   resolved source path, so a lexical symlink alias to the pinned file may
   satisfy the check. Function origins are accepted if their `co_filename`
   resolves to any one of the three allowed files, rather than the specific
   expected file. Runtime-replaced function objects or altered line-cache
   contents are also outside the current source-byte check. Before reuse in a
   security-sensitive context, bind exact expected module/function identities
   or parse the pinned source bytes directly and validate function origins per
   role.
4. **The optimization changes the observation window under concurrent writes.**
   It removes an early pass of current-source content hashes. The final current
   and archive comparisons remain, but the verifier is not a filesystem
   snapshot and has no lock around all writers. Arbitrary concurrent mutate
   and restore sequences can be observed differently. Preserve the existing
   caller lock/checkpoint contract or add a separately reviewed snapshot/lock
   protocol before claiming equivalence in a concurrent mutation setting.

## Existing timing comparison

`actual-comparison-r1.json` reports one serial local comparison: original
19.924627 seconds, deduplicated 15.098998 seconds, with both returning the same
freeze SHA and before/after source pins unchanged. The original ran first, so
filesystem warming/order and concurrent load can affect the sample. This is not
a controlled benchmark, guaranteed speedup, or basis for campaign ETA. Root
retains sole promotion authority.

