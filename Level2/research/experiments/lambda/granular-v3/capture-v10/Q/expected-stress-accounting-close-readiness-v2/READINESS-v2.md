# Post-qualification command readiness audit

This is a source inspection, not an executed campaign or a passed admission gate. No reserve contents were read.

The current controller implements cumulative `run --until` aliases and the schema-4 model routing. `campaign.py` main routes the frontdoor plan and checks each resulting gate before advancing. `operations.py` declares the ordered phases. No additional alias patch is needed for the inspected readiness/qualification/discovery/confirmation/reserve sequence.

Before cumulative confirmation, prepare and review a SHA-pinned model runbook with the required `discovery`, `qualified_T` and `evaluation` manifests. Supply both `--model-runbook` and `--model-runbook-sha256`. `model-inputs4` is a separate command; the discovery alias does not silently generate these inputs. Their actual measurement identities must be derived after qualified discovery; no manifest or fitted model has been fabricated here.

Final `close` requires report/reserve/platform-reserve/platform-auxiliary gates, then checks pending attempts for non-reserve blocks; its explicit loop skips reserve because the strict platform-reserve gate already validates reserve terminality. Close and archive handling retain integrity metadata under the procedural seal. Integrity-only gate binding is necessary bookkeeping, not reserve outcome analysis; no extra source fix is identified by this audit.

All later commands remain gated on actual qualification, complete evidence, model freeze and confirmation. The reserve remains sealed, and the archive/report/cleanup work remains outstanding.
