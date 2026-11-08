# Post-qualification command readiness audit

This is a source inspection, not an executed campaign or a passed admission gate. No reserve contents were read.

The current controller implements cumulative `run --until` aliases and the schema-4 model routing. `campaign.py` main routes the frontdoor plan and checks each resulting gate before advancing. `operations.py` declares the ordered phases. No additional alias patch is needed for the inspected readiness/qualification/discovery/confirmation/reserve sequence.

Before cumulative confirmation, prepare and review a SHA-pinned model runbook with the required `discovery`, `qualified_T` and `evaluation` manifests. Supply both `--model-runbook` and `--model-runbook-sha256`. `model-inputs4` is a separate command; the discovery alias does not silently generate these inputs. Their actual measurement identities must be derived after qualified discovery; no manifest or fitted model has been fabricated here.

Final `close` requires report/reserve/platform-reserve/platform-auxiliary gates, then checks pending attempts for non-reserve blocks; its explicit loop skips reserve because the strict platform-reserve gate already validates reserve terminality. Close and archive handling retain integrity metadata under the procedural seal. Integrity-only gate binding is necessary bookkeeping, not reserve outcome analysis; no extra source fix is identified by this audit.

The cumulative `run --until qualification` alias currently stops at its standalone `platform:stress` step on the retained historical sentinel, before final qualification can apply the exact accounting route. Candidate v1, which unconditionally omitted that step and copied its predicate, was rejected and preserved at `Q/run-until-qualification-stress-route-candidate-v1/`. Candidate v2 is design only at `Q/run-until-qualification-stress-route-candidate-v2/DESIGN-v2.md`: preserve ordinary/current platform-stress behavior, and allow only the exact sentinel route after evaluating a source-hash-pinned AST projection of the existing frozen qualification validator. It remains NOT IMPLEMENTED, NOT INSTALLED, and NOT ADMISSION evidence; do not implement until the exact frozen campaign source pin and AST span are reviewed. Final normal qualification remains mandatory before auxiliary/discovery.

Until review and source identity qualification, run the remaining ordinary steps individually after platform calibration: `python3 python/campaign.py overhead`, `python3 python/campaign.py platform --block overhead`, `python3 python/campaign.py faults`, `python3 python/campaign.py platform --block faults`, `python3 python/campaign.py operator-mapping`, then `python3 python/campaign.py qualification`. Each command retains its existing prerequisite and current-gate checks.

All later commands remain gated on actual qualification, complete evidence, model freeze and confirmation. The reserve remains sealed, and the archive/report/cleanup work remains outstanding.
