# Historical final-auditor review byte closure

This finite read-only audit covers the three preserved final-auditor reviews:
initial REVISE (`4c9bd8…`), corrected pins (`8af5b6…`) and frozen packet review
(`6a577…`). It does not mutate those reviews or their frozen candidate packet.

`audit_review_bytes.py` checks every explicit byte reference, the nested source
contracts' managed source subjects, and the final inventory's members. Resolution
uses only the exact requested path, separately recovered bytes, content-addressed
source objects, and the finite final/runtime-bridge candidate layers. Every
alternate location must match the requested SHA-256 and byte size. A canonical
future installed path is reported against its actual matching staged location;
it is not represented as already installed.

`report.json` currently reports `PARTIAL_MISSING_HISTORICAL_BYTES`. Exactly one
referenced object remains missing:

- Original initial source contract, 8,520 bytes,
  SHA-256 `e420e078f00d57eb48725eb520746a58546e8ab9ad53ba30d50952df3421f333`.

The two named original regression actions had empty input-snapshot lists. Current
files and finite retained base layers did not provide those exact contract bytes.
Attempts to reconstruct the old contract from known prior pin JSONs and an
obvious precache helper form did not match its hash. No substitute is accepted.
The current final contract's exact bytes cannot prove the old contract's content.

The corrected review's earlier 5,194-byte test source was recovered exactly in
`recovered/1c70f0071ac140325eaa537fb2650409206074bfcbfb3b37fd1c595baa1e6060`.
The later dependency-union test method and its added import were removed from the
retained final test source; the resulting bytes exactly match the old review's
SHA-256 and length. `recovery-receipt.json` binds that transformation, source,
review and recovered output. The original final test is unchanged. Recovered
bytes are separate and mode 0444; identity still depends on hash verification.

All other currently enumerated references, final inventory members and finite
managed source subjects are byte-verified. Repeated subjects are retained per
origin in the report rather than counted as different source files. Full archive
closure must remain partial until the exact missing initial contract is recovered
or the missing evidence is explicitly documented as unavailable. A superseding
successful review does not erase the initial review's provenance requirement.

No cloud operations, active source edits, gate edits, reserve reads or review
rewrites were performed.
