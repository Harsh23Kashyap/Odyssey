# Output role build runner v1

This runner is pinned to the archived output source candidate `archived-r3`, candidate manifest SHA-256 `4e7b92ec8dc816613008daf1974e3e6b4888e90fc1b78fc3e18af58a789da35c`, and file-list SHA-256 `32980407a9c7bf027892a153ed4b92d931c6e020cac1454354f6015eb06d4f93`. It verifies every listed file, rejects symlinks/unlisted files, verifies the pinned Cargo Lambda/Zig executables and source archive, and requires 48 GiB free before producing a plan. The source closure includes every checksum-declared vendored registry file, including legitimate nested `src/target` source paths; only three known crate-root generated target caches are excluded.

Default mode writes only a new plan JSON below this directory's `plans/` folder. `--execute` is an explicit opt-in. Execution revalidates source and toolchain identities, requires the external output directory not to exist, writes only under `evidence/build/output-role-candidate/<candidate-manifest-sha>/attempt-1/`, and polls free space once per second. If free space crosses the configured 48 GiB floor, it interrupts the build process group and records a stopped run. The command builds only the output-role `bootstrap`; it does not build or alter the main worker or telemetry extension. It does not use AWS.

Example plan preparation:

```sh
python3 evidence/qualification/output-only-deployment-v2/output-build-runner-v1/build_output_role.py \
  --plan-output evidence/qualification/output-only-deployment-v2/output-build-runner-v1/plans/archived-r3-build-plan-v1.json
```

The pinned Cargo Lambda executable is called as `cargo-lambda lambda build ...`; its real CLI help is checked by the test suite. The runner does not create or publish the source archive. It verifies the local source freeze and full archive-member SHA-256 readback at `evidence/qualification/output-only-deployment-v2/source-freezes/archived-r3/`. The plan records the S3 full-object receipt as `PENDING_NOT_REQUIRED_FOR_OFFLINE_BUILD` until that receipt exists; the local archive and its byte verification are the build inputs. If an S3 receipt is present, the runner also verifies it against the frozen candidate and archive. The object is unversioned; a receipt records full-byte verification without claiming stable-version protection. Restoration must recheck every byte against the pinned SHA-256. This runner performs no AWS calls.

A successful local binary build would still leave the output role unqualified and not admitted. A distinct output-role binary/build manifest, package/index review, Linux runtime qualification, and deployment/admission gates remain necessary. The main role identities in the source candidate are provenance only and are never output-role build proof.
