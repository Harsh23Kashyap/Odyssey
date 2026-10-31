# Explicit CreateFunction version receipt finalizer v2

This staged tool addresses an unavailable `ListVersionsByFunction` permission
without pretending that listing succeeded. All four prior reviewed
`CreateFunction(Publish=True)` calls returned explicit version `1`. The producer
selects that actual response version and obtains fresh qualified configuration,
latest configuration, ownership tags and exact layer readback. It never infers a
version from a function name or claims there are no other versions.

The plan binds each actual durable transport intent, saved projected create
result, original command STARTED/SUCCEEDED receipts and command stdout. The stdout
must exactly equal the saved result. The action must name the reviewed transport
tool, correct memory, project directory and `create` operation. The original
transport review's exact tool identity and target scope are checked.

The transport saved selected response fields, not the full raw AWS response.
There is no invented original create-response ARN or account. The fresh qualified
`GetFunctionConfiguration` must return the explicit version and exact qualified
ARN for the configured account, region and name. Native session creation checks
the actual STS account. Native `validate_function` checks code, role, memory,
architecture, environment, storage, timeout, layer and readiness. Fresh latest
configuration and ownership tags must also match. Layer signed download URLs are
excluded from retained readback metadata.

## Interface

Use the pinned project SDK environment and normal action recorder.

```text
python -B finalize_receipts.py inspect
python -B finalize_receipts.py readback
python -B finalize_receipts.py finalize --review /absolute/actual-review.json --review-sha256 ACTUAL_SHA256
```

`inspect` performs native local launch/source/generation checks and binds the
actual creation evidence; it makes no SDK call. `readback` uses only STS and
read-only Lambda APIs and prints observations. `finalize` requires an independent
real bounded review binding this exact tool and plan with status:
`BOUNDED_GO_FOR_EXPLICIT_CREATE_VERSION_RECEIPT_FINALIZATION_NOT_QUERY_ADMISSION`.
It must set `function_receipt_finalization_authorized=true`,
`index_or_gate_issuance_authorized=false`, and `query_admission=false`.

Root holds the native campaign lock. One genuine global native preparation at 1769 MB checks every native launch
precondition, source closure and generation before the batch. All four memory
configurations are then derived with the actual native `function_config`; each
is checked against its original durable creation intent. A second genuine global
preparation runs after all four readbacks and before publication. The full frozen
configuration, source/build/package/layer identities, generation directory and
prefix, tags, package path and every memory-specific configuration/version are
compared to the original serialized snapshot. No scientific or per-function API
check is skipped or cached. This reduces repeated full-source preparation from
eight calls to exactly two for a batch. `inspect` needs only the first call. Only actual machine
function rows `1769.json`, `3072.json`, `6144.json`, `10240.json` can be written in
the currently matching native generation directory. They retain explicit-version
selection provenance and `list_versions_performed=false`,
`version_uniqueness_claimed=false`. A durable separate finalization intent is
written before those rows. Existing differing rows are never overwritten. Resume
retains the first genuine readback bytes and only tolerates fresh API response
metadata/readback differences after another successful live validation; all
identity, configuration, create evidence and review bindings must remain exact.

No deployment index, gate, source file or configuration is written. No Create,
Update, Publish, Invoke, delete or ListVersions API exists in this producer. After
finalization, root must run **unchanged normal native deploy**, whose existing-row
branch independently fetches the qualified version and validates it before
writing its actual generation index and deployment gate. Downstream readiness,
stress, epoch and query admission gates remain separate.

## Why explicit selection is sufficient

The native version-list fallback discovers which version to adopt when a prior
creation outcome is unknown. Here the actual successful create response supplies
the version directly, matching the native fresh-create path's selection rule.
A known immutable version plus exact fresh readback proves the selected runtime;
it does not prove uniqueness across every published version. The report keeps
that distinction explicit. If any selected response, qualified readback or
ownership binding fails, this tool stops rather than requesting a fabricated
listing result or issuing a gate.

Ten tests check all four actual creation evidence chains, tampered command
stdout, exact live version/ARN/code, owner/layer mismatch, signed-URL exclusion,
no listing/create/invoke calls, native consumer row validation, durable-intent
ordering and metadata-only resume. These are local evidence/mocked API tests;
no cloud operation or real function row publication has been performed by the
package author.


The two new producer-path regressions use the actual native function-config and
index-consumer implementations, real saved four-function create evidence and
mocked global preparation/network calls. One proves exactly two global helper
preflights at 1769 MB, four per-function readbacks, and acceptance of the four
produced rows by the actual native index validator. The other changes the 6144 MB
postvalidation configuration and proves publication is never called. Native
consumer validation is performed in memory only; no real index is written.

The separately frozen v1 package and its review remain unchanged. V2 needs its
own exact plan/tool-bound review before use. The creation plan bytes are the
same, but their physical v2 plan reference and producer tool identity differ.
