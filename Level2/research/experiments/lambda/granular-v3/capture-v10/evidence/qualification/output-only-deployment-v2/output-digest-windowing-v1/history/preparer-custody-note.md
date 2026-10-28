# Source preparer byte custody

The root source-preparation action used the exact
`prepare_source_candidate.py` bytes with SHA-256
`890586cbfe33ecd81145d5852f7ae976316e3f9eb6947d31e054726265cb945c`.
Those exact bytes have been restored at the package's top-level
`prepare_source_candidate.py` so the action can be reproduced and audited.

The later variant with SHA-256
`700228c99935ceb94d07d3d157914c0127cd349b75a731f624394f94e7845a29` is
preserved as `prepare_source_candidate-700228-not-executed.py`. It changed the
focused test-filter metadata/command selection after the source-preparation
action. It was not used for that action and is not interchangeable with the
890586 source-preparation proof. The prepared candidate manifest remains
unchanged.
