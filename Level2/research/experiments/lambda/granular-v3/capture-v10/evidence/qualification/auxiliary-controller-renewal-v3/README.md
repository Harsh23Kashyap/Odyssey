# Staged auxiliary qualification provenance closure

STAGED ONLY. No active source, source freeze, role manifest, qualification gate, worker or deployment was changed. The v2 package is preserved. Five candidate files are exact v2 reviewed copies. Only `auxiliary_roles.py:qualification_artifacts` changes production behavior.

The previous collector loaded and validated the strict W role which T aliases, but returned only T artifacts for the ordinary qualification action. Validation alone did not put W authority bytes into that action's explicit output set. The new collector adds the fixed W manifest and its eight direct hash-bound files: package, cell catalog, fixture catalog, deployment index, qualification receipt, source freeze, build manifest and build recipe. It also adds the fixture-source manifest, every per-fixture archive receipt, and any explicitly declared W qualification `evidence` reference list. The current v5 W receipt has no such list. Its Linux and metadata hash-only fields are not converted into inferred file paths.

Every returned reference passes the existing exact-fields, in-root scope, no-symlink and byte-SHA checks. Paths are normalized for de-duplication; conflicting SHA declarations for the same path reject. Arbitrary nested JSON strings are not traversed. T manifest, qualification, plans, references and the fixed five-document witness remain included.

The tests exercise the actual collector and path/hash guard on synthetic W/T trees. One test runs the actual strict W loader against the existing independent valid W-fixture builder, without mocking that loader, then verifies the W reference closure. The T loader and generation resolution are test seams in these collector tests; they do not claim a real 112-cell T qualification. The prior nine combined module/witness/selection and fake-SDK controller tests remain, with fresh v3 paths and candidate identities, plus an identity-manifest check. No AWS client is created by these tests.

Run offline:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover \
  -s evidence/qualification/auxiliary-controller-renewal-v3 -p 'test_*.py' -v
```

The complete package still requires root review, live W/T identity issuance, controller/source compatibility renewal and normal ordinary qualification before active installation. Returning these paths establishes intended action coverage; it is not evidence that an ordinary action has already archived them. Large source/native/trace archives remain separate existing contracts. No reserve path is read; the protected-scope regression supplies only a nonexistent protected reference and confirms refusal before any file access.
