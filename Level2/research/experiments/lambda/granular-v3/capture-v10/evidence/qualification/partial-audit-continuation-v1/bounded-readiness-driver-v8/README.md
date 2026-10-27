# Bounded readiness V8 finalized candidate

V7 and its original failed terminal remain unchanged. V7 completed two additional fully qualified workers, then its audit integration stopped while parsing a successful local audit preflight: the preflight emits one JSON object and the DNS wrapper appends pretty multiline JSON. The old integration incorrectly parsed one JSON value per line. This is a local evidence-consumer failure, not a reason to rerun completed SQL.

V8 changes only this evidence integration and continuation baseline. `json_docs` uses the same strict complete JSON stream parser as reviewed V6 command attribution, including duplicate-key, invalid UTF8, malformed/trailing and nonobject rejection. Both preflight and fullGET apply consumers require exactly one matching semantic result envelope, rejecting duplicated status objects instead of picking the first. Command action attribution, ACK ownership, native/controller/gates and other admission guards remain unchanged.

Final candidate requires32accepted,42workerD/O,14analysisD/O,774combined,143sharedreadiness,8remainingcells and atmostfour two-query batches. Root independent fullGET audit b1ff753eff0e493b9ce8d867ab7ec929 verified the accepted batch with zero Lambda/ledger operations. V8 pins original audit-terminal.json SHA f94cb6492ab78a875b3645f72256d86c7f6741dfcd63efef8d108c84da971594. Read-only local inspection confirms42/42 workers,14/14 sessions, global774 and shared143; actual driver preflight also requires32 accepted. The pending original is preserved under review-originals. No query is dispatched by this preparation.

37 offline tests passed action c33e65cbdc9541e7939238cf645b118d. Added cases cover the exact historical preflight5369byte stdout including actual pretty DNS wrapper, both complete consumer paths with multiline wrapper, duplicated semantic result/preflight envelopes and malformed inputs. Actual admission still requires root's independent audit, final proof pins, frozen candidate review and a passing operational preflight.

Owner recipes from capture-v10, in the pinned offline Python environment:

```text
python evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v8/run_bounded_readiness.py --root . --qualification-sha b182e10d3c58dca4109062d92820a5a7df91d9e2f7ff6061a6b67dbd242c0b79 --preflight
python evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v8/run_bounded_readiness.py --root . --qualification-sha b182e10d3c58dca4109062d92820a5a7df91d9e2f7ff6061a6b67dbd242c0b79 --apply
```

The apply recipe is not an execution receipt. Owner operational preflight and final independent review remain required.
