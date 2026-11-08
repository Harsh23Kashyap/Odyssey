# Isolated campaign-source candidate: historical platform-stress alias

Status: `ISOLATED_SOURCE_CANDIDATE_NOT_INSTALLED_NOT_GATE_EVIDENCE`.

This candidate starts from the unchanged frozen `python/campaign.py` source (110,982 bytes, SHA-256 `3e65a33fa6f0d8795ae8c1909d1ae5764afbf10bd3c1061edb3b671f59a9ba7a`) and its same-hash archived source object. Only three source edits are proposed in `python/campaign.py`; see `campaign.diff`.

The current `qualification_platform_evidence` stress branch is factored verbatim into `_platform_stress_evidence`. It first requires the current ordinary `stress` gate, then uses the existing exact historical sentinel, receipt binding, expected-failure accounting module pin, expected 14/4/18 accounting, and exact missing-ID set. Qualification still requires all current non-platform gates and platform readiness/calibration/overhead/fault gates, then invokes the helper and proceeds through the original qualification logic.

The cumulative alias main loop changes only its `platform-stress` checkpoint: for exact sentinel bytes it calls that same helper and accepts only its normal successful return; otherwise it still requires the ordinary platform-stress gate. Every other checkpoint keeps `require_gate`. Direct `platform --block stress` command routing is unchanged. No gate is written, promoted, or marked complete by this exception; final qualification remains required.

Validation: `validation-v1.json` records six tests passing, including a live read-only evaluation of the exact current historical proof (14 accepted, 4 expected failures, 18 historical exclusions; platform gate remains ineligible and unwritten), AST equivalence of the factored branch, unchanged backend hash, strict current-stress ordering, other-gate checks, and direct platform-path preservation. Maintenance action `51f2330767ac4fd6adea7247ef312671` captured this run. No child command, AWS/network operation, worker dispatch, reserve access, or core source change was performed.

The root has also reported that the current platform-calibration evidence index is stale/incomplete. This candidate does not bypass calibration or any other gate and does not resolve that separate source-transition issue. The candidate must be reviewed, integrated into a separately reviewed controller transition, and frozen/qualified as new source before installation. The previously rejected v1 and isolated facade v3 remain preserved.
