# Fixed live V5 episode assessor

Source-only utility for transaction 35bc6551fc38495fbd20ec366ac01bd9. It refuses before a successful actual transaction terminal and ACK cleanup, and writes only a new output child of this packet. No terminal result is claimed while the runner is live.

After actual terminal, from capture-v10:

```sh
python3 -B evidence/qualification/calibration-v5-live-episode-assessor-candidate-v2/assess.py --outer-action ACTUAL_OUTER_ID --native-action ACTUAL_NATIVE_ID --output evidence/qualification/calibration-v5-live-episode-assessor-candidate-v2/actual-1
```

It matches the exact before ledger SHA/dispatch prefix, terminal prefix/output hash, new IDs, complete terminal set, eight saved qualification flags, native CellState cohort/cap logic and adapter current eligibility, original STOP, source/context refs and action/log/ACK identity joins. Current source and runtime snapshots remain distinct. All charges remain counted. A later ledger suffix is excluded by matching the terminal prefix SHA.

Output is an assessment candidate requiring independent review, never a next-batch approval or full calibration gate. No source validators, native operational module imports, SDK or locks. AST execution is limited to the installed three named state/projection definitions. Qualification flags are checked as recorded, not independently rederived from raw bodies/remote objects. Current carried historical proofs are not a new full replay. Three tiny tests cover missing terminal, failed ACK cleanup and protected/symlink refusal; they are not an end-to-end actual terminal qualification. Root must supply actual IDs after completion; successful production path is pending actual use/review.

V2 preserves V1 and corrects its misleading historical cell-state projection: current-runtime-only states and scientifically carried historical overlay are separate outputs. The exact bound original document, every original proof ref and historical prefix are freshly hash verified; admitted runtime manifest status is required. Retained IDs and matching eligible outcomes are checked. The original binding staged activation flags are not relabelled; this utility does not reissue admission. No global/shared budget claim: actual native dispatch remains authority.
