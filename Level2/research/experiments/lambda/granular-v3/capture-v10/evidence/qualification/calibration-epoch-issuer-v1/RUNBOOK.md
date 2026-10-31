# Local epoch issuer

The issuer is local and has no AWS client calls. Default commands are read-only preflights. `--write` is explicit and uses exclusive file creation: an existing output stops, even if identical. It never installs active policy/source or creates campaign gates. The root engineer is the sole executor of real issuance.

First rerun these local checks from capture-v10:

```sh
python3 -B evidence/qualification/calibration-epoch-controller-candidate-v4/test_candidate.py
python3 -B evidence/qualification/calibration-epoch-native-integration-v2/test_native_integration.py
python3 -B evidence/qualification/calibration-epoch-issuer-v1/test_protocol.py
python3 -B evidence/qualification/calibration-epoch-issuer-v1/preflight_actual.py
python3 -B evidence/qualification/calibration-epoch-issuer-v1/issue_epoch.py --help
```

The actual read-only preflight discovers previous identities exclusively through the existing archive-auditor compatibility receipt; it neither reads protected measurements nor changes that receipt. The policy command can also receive these explicit previous paths:

```sh
python3 -B evidence/qualification/calibration-epoch-issuer-v1/issue_epoch.py policy --root . \
  --previous-index evidence/deployment/generations/8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f/223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8/index.json \
  --previous-freeze evidence/qualification/platform-group-allocation-v1/helper-small-arena-v1/local-readiness-controller-only-v1/inputs-8e9c080bdedb/immutable-inputs/8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f/evidence/source/freeze.json \
  --previous-build evidence/qualification/platform-group-allocation-v1/helper-small-arena-v1/local-readiness-controller-only-v1/inputs-8e9c080bdedb/immutable-inputs/223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8/evidence/build/manifest.json
```

To issue a candidate, add `--write --output evidence/qualification/calibration-epoch-issuer-v1/static-policy.candidate.json`. Writing directly to python/calibration_epoch_binding.json is refused. After independent review, the root promotion step installs reviewed source and static policy, then performs normal verify-local, source freeze and build with native artifact reuse qualification. The issuer does not perform that promotion.

Next use `creation-intent --root . --admission-source <reviewed relative successor module> --admission-sha256 <verified SHA>` without `--write` first. Only after actual new freeze/build/local gates pass may the root add `--write`. The intent is derived at that generation's directory and does not refer to future deployment objects. It returns invoke_allowed=false. Root then executes the explicitly scoped native `deploy --deployment-purpose calibration` through the normal runbook, with ordinary cloud gates.

After actual new immutable deployment and required renewed readiness/stress evidence, run `native-equivalence` with the same root/admission arguments, first without `--write`. Issuance executes a real STARTED→computed equivalence→terminal ActionReceipt and saves native-equivalence.json. Record the returned action_ref.path.

Finally run `epoch --equivalence-action <that actual terminal path>` with the root/admission arguments, without `--write` first. The actual native source/artifact, generation/index, gates and equivalence action identities must pass. Only then can root issue calibration-epoch.json and have the native loader revalidate it. The issuer still returns invoke_allowed=false: normal campaign invocation, controller/shared lock, complete current failure guards and every dispatch budget remain mandatory.

Failures or interrupted writes remain visible. Do not delete/rewrite issued artifacts to force a rerun. Review any conflict and use a genuinely new source/generation when identities changed. The original allocation failure remains unresolved; native-byte equivalence is not a fault-fix claim.
