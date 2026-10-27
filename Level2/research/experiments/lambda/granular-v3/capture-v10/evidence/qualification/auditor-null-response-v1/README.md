# Staged auditor null-response error handling

Evidence-only fix. Active source is unchanged. No AWS, query, or reserve action is performed by this package.

Actual botocore ReadTimeoutError can expose response=None. The current _get_json exception handler assumes response, Error and ResponseMetadata are dictionaries and can replace the transport exception with AttributeError. The staged fix checks each dictionary boundary, preserves existing explicit allow_missing 404/NoSuchKey/NotFound behavior, and raises SessionAuditError("SESSION_OBJECT_GET_FAILED") from the original exception. It adds no retry and cannot re-invoke a worker.

The original handler used `from None`; explicit causal chaining is an intentional change so the underlying exception type is inspectable. The public wrapper message remains fixed. Callers displaying full tracebacks should keep the existing treatment of endpoint metadata.

Focused action 6ef647a15396489480437c5edeecda60 passed 3 tests with subcases for actual botocore ReadTimeoutError (allow_missing on/off), absent/None/non-dictionary outer and nested error envelopes, AccessDenied, and explicit missing-object controls. Initial action 712e82666d2341f7a2a95416e26f49cf failed in a test fixture because constructing ClientError itself with None metadata raises AttributeError; that original fixture is preserved. Malformed envelopes now use a custom exception, while valid 404 and timeout tests retain actual botocore exceptions.

Existing client tests also passed against the staged module through run_existing_client_tests.py, action c6c2097b8e8646b6a3481ff118e44ba7. No active Python file was replaced.

Inspection found only the two adjacent unsafe response-access expressions in this file; other _get_json callers use this central handler. Integration still requires the project source/qualification bridge gates, not a direct edit under the existing frozen source.

Original active client SHA256: 8b7140df0cd8814075893f496e96ff5ee747558c1d6b1c16f5f40998f28eca15.
Staged client SHA256: ab38188d57cefe120e9b5a9b47fd3f8af6d33b8fe0bdb04d75d9f6aa9ea453ee.
Focused tests SHA256: bcfdd8851699c1ed0dc1380dc784e1793b238e232287b7132ce43ca91e07b170.
