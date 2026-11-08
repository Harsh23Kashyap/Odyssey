# V2 facade: remaining work for full runbook delegation

Status: review note only. The isolated qualification candidate remains uninstalled. No broader implementation is authorized by this note.

## Validation gap closed in this candidate

Standalone historical stress proof validation now calls the frozen backend's ordinary `require_gate(root, "stress")` before source projection or accounting evaluation. The alias path already completed the stress child and checked its gate before reaching the platform-stress checkpoint. A focused test verifies that a failed current stress gate prevents the accounting loader from running. The historical projection still requires the exact sentinel and returns metadata only.

## Work still required before a full canonical interface

- Extend the facade from `run --until qualification` to every reviewed command and cumulative boundary. Obtain plans from the frozen `model_production_adapter.cli.frontdoor_plan` and `operations.resolve_command_alias`; keep every ordinary command's existing gate check and failure semantics.
- Preserve schema-4 offline model operations. Validate the explicit model runbook path and SHA, pass its role-bound manifests through the frozen frontdoor, and keep freeze/evaluate/report/replay routing unchanged. Offline replay must remain offline and require the frozen model and exact replay authority.
- Support approved sealed capture flows at the existing outer boundary. Permit only explicit sealed scope for reserve capture and required integrity gates; reject export, unseal, rehydrate, cleanup, and arbitrary reserve commands from the facade. Keep protected bodies sealed and public receipts redacted.
- Add durable facade-level orchestration receipts: fsynced STARTED and terminal records, exact planned argv and source/input pins, child action IDs, gate hashes/status after each child, and append-only journal links. On interruption, stop for manual reconciliation; resume only a child whose immutable terminal receipt and gate bindings revalidate exactly. Do not auto-retry uncertain children.
- Add fake-executor tests for all command families, schema-4 role mapping, sealed boundary enforcement, interrupted/partial action handling, child failure propagation, exact resume validation, and gate tampering. Keep live checks read-only and limited to the existing stress proof.
- Review the separate candidate package/version identity and entrypoint placement. Keep the historical parent `python/campaign.py` and frozen CAP backend untouched; do not install or claim admission until package/source identity review and qualification complete.

The facade is therefore a working, bounded qualification-only candidate, not the full runbook interface. The final ordinary qualification gate remains mandatory before auxiliary or discovery work.
