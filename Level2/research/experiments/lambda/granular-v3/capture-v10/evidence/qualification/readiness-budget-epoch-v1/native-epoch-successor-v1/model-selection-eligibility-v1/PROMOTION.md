# Inactive model-selection correction

No files in this directory grant scientific, readiness, budget, deployment or reserve admission. No model has been fitted.

## Exact proposed active changes

Copy only the six changed rows from complete-staged-manifest-v1.json after root review. All other complete-staged-v1 files are unchanged import dependencies, not additional proposed source edits. The two selection changes are models.py and runtime/core.py. The other four are both protocol documents, runtime/schema4.py PROTOCOL literal, and runtime/adapter-pins.json. issuer-pins.json was independently regenerated and remains byte-identical because its seven inputs did not change.

1. Preserve current six canonical files and verify their bytes against history/complete-stage-before. Refuse drift; do not blindly apply after another source update.
2. If batching other approved controller changes, regenerate adapter-pins.json from the final staged canonical source for its existing exact 47 keys. Regenerate the seven issuer pins too; update only when their actual sources differ. This is source rebinding, not qualification issuance. Do not add paths or omit failed pins.
3. Recompute SHA256 of the exact amended analysis/model-protocol.json bytes and set schema4.PROTOCOL to that digest. Preserve the immutable legacy scientific closure and legacy schema3 validation/replay functions.
4. Run these 11 isolated selection/protocol tests plus existing model tests and the full canonical Python suite against the final staged closure. Existing tests expecting C operational selection require explicit expectation updates; never weaken grouping, target, source or held-out proof checks.
5. Review exact final six-file diff and all test receipts. Promote the source changes only through the existing recorded controller-source transition; run canonical verify-local and freeze-source, and the approved controller-only build rekey/provenance process. Native worker/helper/toolchain/packages remain identical; no native rebuild is implied. Existing readiness/deployment identities do not automatically transfer to a new controller freeze.
6. Preserve old schema3 bundles and their historical C replay. New schema3 freezing can choose A/B only; schema4 freezing can choose A/B/C_W/C_R. C remains present in results and models for comparison, but is excluded before the best-error threshold and from both selected objectives. No historical bundle is relabeled as newly selected under this protocol.
7. Existing schema4 source/protocol pin checks reject old schema4 bundles under this changed runtime. Keep their exact old runtime closure for historical replay; never rewrite their hashes. Before eventual discovery, bind the final exact runtime/protocol into the existing explicit model runbook/manifest process. Actual data suitability and model-target success remain untested.

The private legacy scientific closure is byte-identical. Its old C fitting implementation remains needed for the comparison model; core.choose is the schema4 selection authority and schema4.validate recomputes both selections through it. Direct models.py freeze primary and secondary selection are also corrected.
