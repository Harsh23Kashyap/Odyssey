# Four-artifact output package archive plan

Draft for root/independent review. No preflight, upload, SDK call or action has been run by this author. This plan archives only the actual worker zip, unchanged telemetry-layer zip, formal build manifest and package proof. It invokes no Lambda and changes no source, deployment, gate, canonical build or main worker identity.

The runner reuses the existing pinned `python/remote_archive.py` `_upload_representation` and `verify_remote_reference` implementation, SHA b16659fa8def2faccf58c8a4fc039b7cca24f96de4921e66a7aed92494c3a66a. Source imports require the exact pinned actions/archive/remote_archive files and module origins. It adds only a finite four-file wrapper and per-file receipts. The configured Edinburgh profile,us-west-1,account356764711652,bucket and campaign prefix are exact plan values; explicit STS must match before S3. Both STS and S3 clients use SDK total_max_attempts1.

The vetted uploader uses `<campaign artifact prefix>/local-cache/objects/<SHA256>` content keys, IfNoneMatch:* for absent objects, and positive complete GET SHA/length/version/ETag verification. Existing objects are verified rather than overwritten. Unversioned/null-version state and mutation limitations are retained exactly in existing verifier receipts. The helper may reconcile a lost PUT acknowledgment only through its full GET; no second PUT is introduced. S3 policy, main resources and archive behavior are unchanged.

Each exact source file has a local SHA/length pin. Each successful complete GET is written immediately to an exclusive local receipt. Failure preserves existing receipts and emits a typed failure record; an existing receipt directory stops rather than overwrites. Final closure rechecks all local artifacts/configuration/source pins and is emitted only after all four full reads pass. The actual worker zip member proof binds the newbb479 ELF; uploading a separate raw ELF is unnecessary. Linux qualification/deployment/campaign admission remain separate.

After review, root executes in the capture directory using the pinned environment:

```text
uv run --offline --python /opt/homebrew/opt/python@3.14/bin/python3.14 --with numpy==2.4.4 --with boto3==1.43.103 --with 'botocore[crt]==1.43.103' -- python python/record_command.py --why 'Validate exact four-artifact output package archive plan without network' -- python evidence/qualification/output-package-archive-v1/archive_package.py --root '/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10' --plan evidence/qualification/output-package-archive-v1/archive-plan.json --plan-sha dc8350b03fc0b5f6cd0b828d8a55b16bde7d9b9d2aba7176cc874f395907b81b
uv run --offline --python /opt/homebrew/opt/python@3.14/bin/python3.14 --with numpy==2.4.4 --with boto3==1.43.103 --with 'botocore[crt]==1.43.103' -- python python/record_command.py --why 'Archive four reviewed output package artifacts through pinned conditional content archive and full GET verification without Lambda' -- python evidence/qualification/output-package-archive-v1/archive_package.py --root '/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10' --plan evidence/qualification/output-package-archive-v1/archive-plan.json --plan-sha dc8350b03fc0b5f6cd0b828d8a55b16bde7d9b9d2aba7176cc874f395907b81b --apply
```

Only root runs these after review. No actual execution outcome is claimed here.
