# Output role build runner v1

This runner is pinned to the archived output source candidate `archived-r1`, candidate manifest SHA-256 `29bfea6b262a8e03856c1d6c791c11dc4d3e0dba1abd4d4fcdc845d3c745eb27`, and file-list SHA-256 `7f442ad7ddc59b6daa3adcac6be5a301fe64063e8a08584605227f7e2827dcb0`. It verifies every listed file, rejects symlinks/unlisted files, verifies the pinned Cargo Lambda/Zig executables and source archives, and requires 48 GiB free before producing a plan.

Default mode writes only a new plan JSON below this directory's `plans/` folder. `--execute` is an explicit opt-in. Execution revalidates source and toolchain identities, requires the external output directory not to exist, writes only under `evidence/build/output-role-candidate/<candidate-manifest-sha>/attempt-2/`, and polls free space once per second. If free space crosses the configured 48 GiB floor, it interrupts the build process group and records a stopped run. The command builds only the output-role `bootstrap`; it does not build or alter the main worker or telemetry extension. It does not use AWS.

Example plan preparation:

```sh
python3 evidence/qualification/output-only-deployment-v2/output-build-runner-v1/build_output_role.py \
  --plan-output evidence/qualification/output-only-deployment-v2/output-build-runner-v1/plans/archived-r1-build-plan-v5.json
```

The pinned Cargo Lambda executable is called as `cargo-lambda lambda build ...`; its real CLI help is checked by the test suite. The runner does not create or publish the source archive. It verifies the local source freeze, archive-member SHA-256 readback, and saved S3 full-object SHA-256 receipt at `evidence/qualification/output-only-deployment-v2/source-freezes/archived-r1/`. The object is unversioned; the plan records full-byte verification without claiming stable-version protection. Restoration must recheck every byte against the pinned SHA-256. This runner performs no AWS calls.

A successful local binary build would still leave the output role unqualified and not admitted. A distinct output-role binary/build manifest, package/index review, Linux runtime qualification, and deployment/admission gates remain necessary. The main role identities in the source candidate are provenance only and are never output-role build proof.
