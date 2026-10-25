# Readiness generation-prefix review v3

These scripts prepare a separate candidate for reviewing the readiness ledger prefix after the new deployment generation is live. They do not invoke cloud APIs, dispatch a workload, change ledger rows, refund attempts, or admit the main campaign.

The issuer requires exact hashes for the current source freeze, build manifest, local qualification, generation index, and six-row readiness ledger prefix. It refuses to run unless the deployment generation resolves from the current build, the index reports `DEPLOYED`, and the generation prefix matches `harsh-lambda-granular-v3-r10-g8b178c97e102-058aa84b`.

Run the issuer only after deployment verification has produced a durable generation index and its SHA-256 is known:

```sh
python3 evidence/qualification/approved-cell-cap-controller-v1/prepare_readiness_restart_review_v3.py \
  --freeze-sha256 8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3 \
  --manifest-sha256 058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976 \
  --qualification-sha256 2b2261bb94cb8476c89b5c1a1f9f8b2cdaa0adac77c8fa25b5154845bbd1c1e9 \
  --generation-index-sha256 <verified-deployed-index-sha256> \
  --ledger-prefix-sha256 e86923cf0a7e443289d51573c7e130e3d014b31b12fab8f88e6bc995a3367380
```

Then inspect the candidate JSON, including all three historical attempts and their unchanged ledger-line hashes. The prior canonical review is retained by exact hash when the root-review operation is run. Only after explicit root review may the approval script be invoked with the SHA-256 of the candidate file:

```sh
python3 evidence/qualification/approved-cell-cap-controller-v1/approve_readiness_restart_review_v3.py \
  --candidate-sha256 <root-reviewed-candidate-file-sha256>
```

The approval operation writes the canonical restart review while preserving the previous canonical bytes under `evidence/reviews/deployment-generation-restarts/history/`. It validates the controller's generation cohort and rolls the canonical review back if validation fails. It never writes to `evidence/raw/readiness.jsonl`; all three historical dispatches remain charged. A successful review accepts only the generation prefix; it does not establish new runtime qualification or main-campaign readiness.
