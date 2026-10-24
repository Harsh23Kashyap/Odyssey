# Proposed readiness repair allowance — not authorized

**Status: `PROPOSED_NOT_AUTHORIZED`**

This proposal requests a narrowly bounded repair allowance for the existing `Q3-sf2-m10240-n1` readiness cell after the runtime repair is qualified. It is a review artifact only. It does not change the campaign policy, grant dispatch authority, or permit a readiness invocation.

## Proposed scope

- Preserve both failed dispatches as charged history: `9f80c58e-9b83-4dd6-8a16-6368ea23e671` and `c2209c6f-0a47-4469-9598-ca8463414e0d`. Neither failure is refunded, deleted, relabeled, or replaced.
- After the current runtime has a fresh source/build identity and passes the required local qualification, permit **at most two additional dispatches** for the exact existing cell `Q3-sf2-m10240-n1`.
- Keep every other readiness cell at its existing maximum of two attempts. No other cell, memory size, scale factor, configuration, or workload receives a retry allowance.
- Keep the shared readiness ceiling at **181** and the global attempt ceiling at **15,584**. Do not reset either counter, refund history, or bypass the global controller guard.
- Each proposed repair dispatch remains chargeable at dispatch time, including rejected, failed, incomplete, or pending outcomes. Dispatch is possible only if the normal live count-only budget check confirms room under both fixed ceilings and all other gates pass. This proposal does not assume a remaining balance.

The two added attempts are a narrow per-cell exception only. They do not create a new campaign or a new root. Unused proposal capacity expires with this repair and cannot be transferred to another cell or campaign.

## Required evidence before any dispatch

The source/build identity fields are intentionally pending. They must be filled from the actual new build receipt after build completion; the prior worker or layer identity must not be reused by label. Before any dispatch, the changed runtime must pass the focused Rust tests, the Linux full-trust-bundle fixture, and the current full local verification/qualification set. The actual deployed generation must then bind to that exact qualified source/build identity. A fresh count-only budget check must confirm both shared and global headroom without opening reserve outcomes.

Any failed or incomplete repair attempt is retained and charged. There is no automatic third attempt, no refill, and no move to another readiness cell. If the two proposed attempts are insufficient, this proposal provides no further allowance.

## Approval boundary

`PROPOSED_NOT_AUTHORIZED` is not approval. No operator, script, or controller may infer dispatch permission from this file. A separate explicit owner authorization and a concrete review of the completed source/build/qualification identities are required before the proposal can be converted into an active budget record. Until then, dispatch remains blocked.

## Policy references

- Existing finite attempt plan: `evidence/budget/attempt-plan.json` (global ceiling 15,584).
- Existing R10 shared readiness allocation: `evidence/budget/r10-readiness-allocation-amendment.json` (shared ceiling 181, no refunds, historical dispatches remain charged).
- Existing controller accounting semantics count every `DISPATCH` record once per distinct campaign root; failure and pending status do not refund an attempt.

This proposal does not edit those policy records or any campaign configuration.
