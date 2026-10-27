# Auditor AWS profile routing review

**Review mode:** read-only source review plus offline tests. No AWS API was called, no credentials or environment variables were inspected, and no operational action was attempted.

## Finding

The new bounded measurement path routes its audit S3 reads through an explicitly configured AWS session and fails on account mismatch before making the S3 client. There is no finding against that source path.

The prior V8 standalone auditor still calls `boto3.client("s3", region_name=...)`, which uses boto3's ambient default session. The V8 source remains unchanged. The bounded measurement package avoids that call in both paths:

- Its standalone audit CLI constructs `boto3.Session(profile_name=cfg["aws"]["profile"], region_name=binding["region"])`, calls STS through that session, checks the returned account against the pinned campaign config, and only then obtains S3 from the same session (`audit_measurement_sessions.py:558-565`).
- The integrated `MeasurementSupervisor.audit_sessions` path does not call that CLI; it obtains S3 from active `controller.session_clients(...)` (`measurement_supervisor.py:176-190`). That existing helper also uses `boto3.Session(profile_name=aws["profile"], ...)`, calls STS, checks the configured account, then creates S3 from that session (`python/controller.py:414-430`).

The phase auditor source itself is pinned in `source-reuse-pins.json`, its V9 reconciler dependency has an explicit SHA pin, and the supervisor requires a hash pin for `python/controller.py` in its reviewed baseline. The eight-session limit is enforced both by the phase auditor (`MAX_SESSIONS_PER_BATCH = 8`) and by the supervisor's session allowance (`measurement_supervisor.py:166-169`).

## Test coverage gap

The targeted offline suites pass, but no current test exercises the credential-construction boundary. `test_protocol_fullget.py` uses a `FakeS3` directly against `audit_plan`; it does not run the CLI profile setup. `test_measurement.py` mocks `audit_sessions` in its full-batch harness. Neither test proves that a wrong STS account prevents S3 client construction/GETs, or that an ambient `boto3.client` default is never used.

Add a mocked unit test for the standalone CLI path before treating that bootstrap contract as regression-tested:

1. Mock `boto3.Session`; assert it receives exactly the configured profile and pinned auditor region. Make module-level `boto3.client` fail if called.
2. Return a fake STS identity for the wrong account. Assert the CLI fails with the account-mismatch code, `session.client("s3", ...)` is never called, and fake S3 `get_object` count remains zero.
3. In a matching-account case, assert S3 is created from the same explicit session after STS and the fake full-GET audit receives that client.

For the integrated supervisor path, retain an assertion or focused test that `audit_sessions` gets the client from `controller.session_clients` and does not create an S3 client independently. If the tested account is also expected to match the auditor Lambda account, assert the configured account and `binding["function_arn"].split(":")[4]` agree before S3 construction; current source validates STS against `config["aws"]["account"]` and pins the binding separately.

## Offline test result

Command run with the pinned offline environment:

```text
uv run --offline --python /opt/homebrew/opt/python@3.14/bin/python3.14 --with numpy==2.4.4 --with boto3==1.43.103 --with 'botocore[crt]==1.43.103' -- python -m unittest evidence/qualification/bounded-measurement-driver-v1/test_protocol_fullget.py evidence/qualification/bounded-measurement-driver-v1/test_measurement.py evidence/qualification/bounded-measurement-driver-v1/test_measurement_scope.py
```

Result: **13 tests passed**. These were synthetic/offline tests; they do not validate AWS credentials, authorization, S3 permissions, or live audit completion.

## Scope boundary

This establishes only the credential-routing implementation in the staged bounded-measurement path. It does not repair the old V8 default-session call, convert the previous AccessDenied result into a credential or IAM diagnosis, or prove current AWS access. No AWS invocation is authorized by this review.

Source file digests are in [SOURCE-HASHES.json](SOURCE-HASHES.json).
