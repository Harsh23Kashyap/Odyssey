# Wrapper v3 append-only frozen lock repair

Candidate NOT_BUILT/NOT_RUN. V2 prepared-r1 lock-resolution failure remains unchanged historical evidence. Do not run cargo generate-lockfile: it re-resolved syn despite copied lock.

Root preparation: PYTHONDONTWRITEBYTECODE=1 python3 evidence/qualification/local-t-stream-wrapper-v3/prepare_wrapper.py --root "$PWD" --destination "$PWD/evidence/qualification/local-t-stream-wrapper-v3/prepared-r1"

Generator preserves every original Cargo.lock byte, appending exactly one local wrapper package with dependency edges to existing packages. It never invokes Cargo. Root then verifies Cargo accepts resolution using cargo metadata --locked --offline --format-version 1 --manifest-path PREPARED/Cargo.toml, and runs prepare_wrapper.py --root "$PWD" --verify-lock PREPARED/Cargo.lock. Reject any lock change or added dependency; verifier now compares full original package records including dependency lists, not only version/checksum. If Cargo requests lock changes, stop and preserve failure; do not re-resolve/update. Root may later cargo check/build --locked --offline only after source/metadata review using approved pinned Linux target/toolchain/cache, readonly production source and external writable target.

Same isolatedworkspace/pathdependency a796 productionlibrary/lambda, original direct requirements/absolute vendorpatches/profile.release. No sourcecopy/edit. Added actual public granular instrumentation install matching local_run and verify_declared_inputs before public auxiliary::run. Nativecompile remainspending; fourPython tests do not proveRustcompilation.

Explicit synthetic257integerParquet/T01SQL, independent Pythonreference from v1; SYNTHETIC_LOCAL_OPERATOR_CODEPATH_WITNESS envelope, benchmarkfalse,SFnull,AWS0. FrozenT01-sf1 is onlySQL/resource selector, neverTPC-HSF1claim. No16MiBbootstrap/helper/allT/widetypes proof. Rootsoleexecutor ofactualfixtures/build/VM/AWS; authorperformed noactualpreparation/Cargo/network.
