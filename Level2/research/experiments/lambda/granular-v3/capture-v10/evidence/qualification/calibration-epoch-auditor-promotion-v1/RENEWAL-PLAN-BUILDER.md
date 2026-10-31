# Exact installed-source canonical plan builder

`build_renewal_plan.py` builds the configured plan consumed by the frozen `calibration-epoch-canonical-renewal-v1` tools. It changes no source, gate, qualification or cloud state. Default operation is read-only and leaves the plan pending root review.

It pins the actual successful native action terminals for phase-one source installation (`ea9c70b31e64420f9b54482aa5755b14`) and the auditor successor (`45cdb0eff058469699ca170a6b26f6b0`). A successful status alone is insufficient: action identity, exact command, root, ordering, pinned promotion-complete bytes, intent, review identity, write coverage, source/after/installed identities and beforeimages are checked. The two superseded phase-one subjects must join the phase-two before identities. The final union must be exactly ten subjects and match current bytes and the named candidate files.

The builder checks the actual real-review compatibility plan SHA `978f850227c5371c8215a9bd602b176fe778a9d2ad6c8195222bcba59336a8e0`, its full 21,143-path delta and hash, exact contract/pointer/review identities, and the managed source hashes. It emits eight actual active module hashes, three frozen renewal tool references, the two real terminal references, supporting promotion evidence references and the verified installation-chain summary. No future source-freeze/build/generation identity is embedded.

The renewal package inventory is pinned to `2e6a087c122cf729095da0f7e24b3831cbdd29099d596e9a96b972939e4a313d`. Any reviewed successor must explicitly renew that pin rather than silently use changed issuer code.

## Root commands

From capture-v10, through the normal command recorder:

```text
python -B evidence/qualification/calibration-epoch-auditor-promotion-v1/build_renewal_plan.py --root .
```

This checks the actual chain and reports the hash/size of the pending plan without writing it. Root reviews the builder, candidate subject map and actual evidence. An explicit root-reviewed write is then:

```text
python -B evidence/qualification/calibration-epoch-auditor-promotion-v1/build_renewal_plan.py \
  --root . --root-reviewed --write \
  --output evidence/qualification/calibration-epoch-auditor-promotion-v1/renewal-plan.root-reviewed.json
```

The output must be new and within this promotion directory; it is never overwritten. `--root-reviewed` is an explicit root declaration, not approval inferred by this author or by a previous successful test. Use the actual output SHA for the canonical preparer's `--plan-sha256`. No actual plan was written by the author.

Four tests passed under action `16aff249bfbb4e29a2a5949ce0f1c5cb`: the actual installed ten-subject chain; rejection of an unrelated successful action; changed/protected references; and refusal to write without explicit root review. The unrelated-action and output-refusal cases use disposable fixtures. The earlier read-only actual builder preflight passed under action `0b4fa75030454f4aabc4c0513e1e3f54`.
