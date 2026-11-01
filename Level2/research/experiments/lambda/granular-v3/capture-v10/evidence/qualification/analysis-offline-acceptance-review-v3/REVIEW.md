# Independent narrow review: offline acceptance V3 root correction

Status: **bounded GO on the reviewed root-isolation correction.** The V2 finding is addressed for the specifically hard-coded Edinburgh capture tree. This is not full science approval, a portable launcher, or an OS sandbox.

## Integrity and source check

Candidate inventory matches requested SHA256 `74f9bbe120abd65d4489d537f720083bc3c86eb612abad12c479be6ef88a3592`. All five inventoried candidate files match their recorded byte counts and hashes. I reviewed the new `isolated_root()` and its tests alongside the retained CLI/bootstrap implementation. V3 takes an absolute original root, checks the original path ancestry for symlinks, resolves it with `strict=True`, resolves the configured live path, then rejects equality, descendants of LIVE, and ancestors containing LIVE before `main()` reads context or imports archived native modules. Dot-dot aliases that resolve into the LIVE family are rejected by the canonical comparison. The test covers LIVE itself, its parent, a child, and a dot-dot alias, and accepts a canonical unrelated temporary root.

The independent archived-launcher path remains supported: the existing child CLI fixture copies the launcher into an independent canonical temporary archive and checks its bytes against `bootstrap_source` in the closure. It also uses copied installed `actions.py` and checks real action receipt/output finalization; scientific adapters remain synthetic.

## Limits

Candidate test receipt records eight synthetic tests passing; root's independent native wrapper has not run yet per task context. Full native discovery/refit, confirmation replay, or science acceptance remains UNRUN. The root guard is tied to a hard-coded Edinburgh research path and must be deliberately rebound/reviewed for another checkout. Python socket/process denial is not an OS sandbox or hostile-code protection. No actual heldout/reserve input, SDK, or lock was accessed. This review gives no native science or runtime execution authorization.
