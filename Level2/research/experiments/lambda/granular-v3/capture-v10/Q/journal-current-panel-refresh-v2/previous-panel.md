### Current state — 7 November 2026

Verified at 2026-11-07T09:04:02.824013+00:00. Readiness is 40/40. Native main source/build 99a0/2731, main worker ABB210 and layer EBA remain unchanged; current controller freeze is C0C072. W18/W19 have root-audited local functional coverage of all 12 output cells. T7 full-SF1 local functional audit passed: 6,001,215 projected l_orderkey rows, 51,276 trace events, nine chunks, 28 verified PUTs. Neither hosted result is Lambda performance or memory qualification.

Calibration is running through the normal controller: 315 charged dispatches, 312 outcomes, 2 resolutions, 1 pending at this snapshot. Disk free is52552998912 bytes, above the unchanged 48 GiB floor. Historical archive bytes remain in S3; exact bounded local caches were released with restoration sidecars and preserved verification receipts.

Current T7/W role integration is being implemented separately; real role deployment readbacks remain outstanding. No granular model is fitted. Discovery, confirmation, sealed-reserve collection, final archive/offline replay/report and scoped cleanup remain. Reserve results are unopened. The older checkpoint narratives below are retained history, not the current state.


<!--................-->
