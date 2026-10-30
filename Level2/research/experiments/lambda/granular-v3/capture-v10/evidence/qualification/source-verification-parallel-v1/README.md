Bounded parallel source digest prototype — staged only

No active source, admitted v4 context, source hook, gate, worker, SDK, ledger or scientific protocol is changed. No real source-closure A/B was run by the author. The root-only benchmark script defaults to no campaign imports/inputs.

Exact scope

pinned_sequential.py is a byte-identical copy of the admitted v4 hardened verifier constructor, SHA7920d227f7300d46622864529a6229b32c38519951b77e082404608845e8ae5e. That constructor attests original archive/campaign/actions bytes and callable code/namespaces against freshly compiled pinned code, then preserves the prior deduplication of discarded identity.artifacts hashes. Parallel construction rechecks original archive bytes before extracting the loop seam from AST. No inspect/linecache trust, fake digest or persistent result cache exists.

Only the original CURRENT/ARCHIVED digest loop is specialized. Both source_paths calls, pending-approval state, full inventory equality and path containment/size checks remain on the serialized main thread. The final freeze-file digest also remains on that thread after all workers join. Constructors and verifier entry explicitly refuse a background thread before source-policy calls. Every valid CURRENT and ARCHIVED file is read to EOF through the unchanged pinned actions.digest,1MiB reads/SHA256, every call. Hash workers call only that digest leaf; no source verifier, generation resolver, approval, gate, budget or policy function runs in them.

Work, memory and failure bounds

-1–4 digest workers; window defaults2×workers and is bounded to8 tasks, with no unbounded executor submission queue. For N artifact rows there are2N independent digest leaves on a valid closure, plus unchanged main-thread work/final freeze digest.
- Coordinator consumes futures in original manifest-row order, CURRENT then ARCHIVED. Completion order cannot change the first exception returned. Path/stat failures are recorded in the same ordered slots. Every submitted future is consumed; no worker exception is silently abandoned. All workers join before return/raise, including when another digest failed.
- Additional failures retain exact total counts and at most8 bounded samples. Only the first original-order exception object is retained/re-raised; exception class/message and conditional hash-field lookup order are tested. This intentionally performs additional later reads after a failure to consume the bounded pipeline/full planned work; the original sequential implementation short-circuits. No later error can make a failed closure pass.
- Digest payload buffering follows unchanged actions.digest:1MiB chunks, potentially old+next chunk transiently live per worker. A conservative controller-side payload-buffer estimate is roughly2MiB×workers, plus Python I/O/hash/thread/future/manifest overhead; this is NOT a hard process RSS cap. Pending tasks≤8 and stored failure samples≤8; no complete file is buffered by the prototype.
- No cross-call cache. A new pool/queue is built each call; repeated mutation is re-read. This does not add a filesystem snapshot or hostile-concurrent-writer guarantee; source files remain subject to the original caller's lock/checkpoint requirements and exact final content checks. New explicit worker/window/main-thread bounds may fail closed; no silent sequential fallback occurs.

Eight normal synthetic scenarios plus a constructor/default benchmark case are covered by9tests. They compare sequential/parallel outcomes on source/native/binary artifacts, same-size current/archive mutation, deletion/addition, symlink, size mismatch, malformed freeze, multiple simultaneous digest failures and a later path failure. Thread assertions prove paths/inventory/final freeze stay on the parent and digest leaves run in workers. Bounds, full future consumption and bounded failure samples are checked. The actual hardened constructor was exercised without calling either verifier on the real closure. The synthetic digest reads fixture bytes; the production constructor binds the unchanged streaming actions.digest.

Final9tests PASS engineering actioneda3c5170d3a4899905af583ed816c85. This is not a new qualified context or runtime result.

Root-only real read-only benchmark recipe

Do not run while the current controller/baseline is CPU-heavy: it would introduce contention and confound timings. Root should review this frozen package and select a settled measurement boundary. Use a new output for each intentional trial; any failed/source-changed comparison is preserved and must not trigger an automatic retry. No locks, SDK clients, action-context hook or global monkeypatch is installed by the benchmark.

From capture-v10, with the existing pinned Python environment, for one explicit trial:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B python/record_command.py \
  --why 'Root reviewed local source verifier A/B only; no AWS or active context change' \
  -- python3 -B evidence/qualification/source-verification-parallel-v1/benchmark.py \
  --benchmark-readonly --workers 4 --order sequential-first \
  --output evidence/qualification/source-verification-parallel-v1/bench-r1
```

A separately chosen fresh reverse-order trial can use --order parallel-first and bench-r2;2workers or1worker are also explicit choices. These are recipes, NOT executed commands. Do not call a single warm-cache serial trial a general speedup guarantee. Pin before/after archive/campaign/actions/freeze and prototype/benchmark bytes; compare both returned freeze SHAs. Source change or mismatch refuses, writes failure evidence and never installs anything. The fixed sourcefreeze8bf… must still be current; after a new source identity, prepare a new reviewed benchmark context rather than quietly broadening this one.

The benchmark compares the admitted sequential-dedup function with the prototype. It does not compare against the older unused-hash version and does not change scientific timings or model selection. It reports local elapsed seconds and queue/task stats only. Root's existing sample b426a67f… (83samples, SHA and path/lstat activity) suggests there is substantial serial path work; this prototype deliberately does not remove or parallelize those checks. Benefit may be limited or negative on many small files, a warm filesystem or an already busy host. No campaign ETA is inferred.

Integration remains a separate review/task: substitute only the exact private verifier factory in a versioned source-pinned context, preserve existing raw-controller/view alias ownership and serialized-entry checks, declare executed adapter hashes in baseline/review/ACK/actions/journals, re-run actual pending/preflight at a settled boundary, and keep all gates/counters/budgets fresh. No such integration or self-admission is provided here.
