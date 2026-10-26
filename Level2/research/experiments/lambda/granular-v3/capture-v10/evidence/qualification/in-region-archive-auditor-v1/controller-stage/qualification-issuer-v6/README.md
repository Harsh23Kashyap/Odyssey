# V6 qualification issuer scaffold

This is a separate, fail-closed issuer scaffold based on the reviewed V4
issuer. It is bound to the current canonical receipt
`52e34ac2330be90b081a16e147fb8c8ebb0461b29390509e44c6d24f50eaac7e` with
1,553 evidence references, the V6 compatibility path, and the current sidecar
SHA-256 `35e0cd6e3016b20f83ea856c8997a27bc70c74ad8eaff861ff6d35fc38eb3fb3`.
The V6 freeze/build and postfreeze proof are pinned. The candidate and review
template are pending preparation; issuance still requires separate root
approval.

When final pins arrive, candidate preparation will append six V6 proof
references to the 1,553 existing rows. It records the immediate canonical
issuance and review, the V4 controller rebind, and the earlier lineage
recursively in `prior_canonical_context`. It also preserves the exact current
canonical bytes at their content-addressed history path before writing the
pending candidate. Repeated preparation refuses to overwrite any existing
candidate or template.

The V4-reviewed CLI review-path protections remain: relative review paths are
resolved from the project root, external paths and symlinked components are
rejected, and action directories must be new, root-contained, and free of
symlinked components. The application path preserves the exact prior bytes,
atomically writes only after an approved review receipt, runs the production
campaign validators, and rolls back on rejection.

No candidate/template has been generated for V6. No canonical, active source,
AWS state, deployment, or SDK operation was changed. The earlier V5 promotion
draft is retained in its original location.

Run the offline scaffold tests with:

```sh
python evidence/qualification/in-region-archive-auditor-v1/controller-stage/qualification-issuer-v6/test_issue_local_qualification.py
```
