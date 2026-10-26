# V4 local qualification issuer preparation

This directory is an isolated successive-rebind issuer, based on the reviewed
V3 issuer. It is bound to the completed V4 freeze/build and root-promotion-v4
proof. The pending candidate and review template are prepared, but issuance
still requires a separate root approval.

The bound identities are canonical receipt SHA-256
`f5f915e35bfddcf82cdcf3945858a228fbb38759df416effed317e7e58092087` and
sidecar SHA-256
`b1e9698bb99e94da07972b7beffaa27646f3739ec97eb04369d61578ae130a1c`. The V4
compatibility receipt is `a7c5420d27ae1f52fbc7d3faca200f81f48221ead2a4c7a614c47fd593c28c6c`.
The final source freeze is
`ad7b9561ecc9d6bcf799a7e6c3ee1a0936c12b2cbf1618cd0c468abb3fb8f788`, the
build manifest is
`3b15162938d4d67a83b5133eaf3d3d5044332648bbbab715be15bbd3776ae5a1`, and the
postfreeze proof is
`601095406e2129672b02b9e501b00d45979b52e14caff8a739da69a0774d1b1a`.

V4 appends six verified proof records to the 1,547 existing references. It
preserves the exact previous canonical issuance, root review, and controller
rebind inside `prior_canonical_context`; the previous `historical_context` and
runtime-generation provenance remain in place. The proof must bind its source
canonical hash to the current V3 receipt before preparation proceeds.

The V4 copy fixes CLI review-path handling by resolving relative review paths
from the project root, rejecting paths outside the project and symlinked path
components, and storing a normalized root-relative receipt path. The action
directory receives equivalent root-bound, fresh-directory checks. Offline
tests cover these path rules, final pin binding, provenance preservation, and
the actual campaign validator call sites.

The generated candidate and review template are under review. No canonical
state, active source, AWS state, deployment, or SDK operation has been changed
by this preparation.

Run offline tests with:

```sh
python evidence/qualification/in-region-archive-auditor-v1/controller-stage/qualification-issuer-v4/test_issue_local_qualification.py
```
