# Runtime99 loader fixture rehydration

The v3 loader tests need exactly the eight files pinned in `fixture-manifest.json`. The staged test code verifies the manifest SHA-256, exact path set, byte counts, and SHA-256 of every fixture file before copying any of them into a disposable campaign root.

`materialize_fixture.py` rebuilds the fixture without network access. It reads six explicitly named metadata files only after checking their pinned sizes and hashes. It obtains the transition gate and adoption helper only from `evidence/source/objects/<sha256>` and checks the archived object's byte count and digest. It does not read the mutable live versions of those source files, follow additional refs, or overwrite any existing fixture file with different bytes. Missing archived source objects fail with `ARCHIVED_SOURCE_OBJECT_REHYDRATION_REQUIRED:<sha256>`; missing metadata inputs fail with `PINNED_METADATA_REHYDRATION_REQUIRED:<path>`.

The materializer uses paths relative to this Q directory and its capture root, so it does not depend on a developer-specific absolute checkout path. After rehydration, ordinary unittest discovery from a disposable capture root is exercised by `run_isolated_tests.py`; that runner does not set a fixture class variable or skip the tests.

The synthetic prefreeze review generated inside each test is marked `fixture_only` and `reviewed_by=test-fixture-not-an-approval`. It exists solely to feed the loader's schema checks while the bridge method is mocked. It is not approval evidence or a substitute for the future independently reviewed v12 prefreeze record.
