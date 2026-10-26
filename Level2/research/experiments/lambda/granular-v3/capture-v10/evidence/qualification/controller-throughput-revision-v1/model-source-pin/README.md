# Candidate C model source-pin revision (staged)

This is a Python-only candidate revision staged for later review and qualification. It has not been copied into or applied to the frozen campaign source.

The fix requires the successful source-freeze gate and verifies the archived source closure before model mapping. It takes the exact two native paths from current production campaign dispatch because `config/model-protocol.json` specifies pinned source hashes but does not enumerate literal paths. It cross-checks mapping identities and current file bytes against the corresponding frozen source rows after mapping generation, and repeats the check before model freeze consumes the mapping. The lower-level validator rejects malformed or duplicate source identity entries.

The production-dispatch regression tests use temporary campaign roots. They create real successful readiness and source-freeze receipts, then mock only broad source-closure verification and unrelated dispatch prerequisites. Tests cover source mutation after readiness, mutation during mapping generation, wrong mapping IDs after restoring source bytes, source mutation after a valid mapping, and malformed/duplicate hashes. Test root discovery searches bounded parent directories for `Cargo.toml`, `config/campaign.json`, and `python/`, so the test can run from this staging tree or when installed under the active `tests/` directory.

`model-source-pin.patch` contains the reviewable diff against `python/campaign.py`, `python/models.py`, and `tests/test_models.py`, with the new dispatch tests. `stage-receipt.json` records file hashes, frozen native source closure checks, and test results. No Rust, config, SQL, vendor source, AWS, reserve, or Cargo actions were performed.
