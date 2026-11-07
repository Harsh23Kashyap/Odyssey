# T112 materializer candidate

This Q-only candidate binds the 112 operator cells to their existing pre-invocation plan snapshots and per-template references. `draft-plan-v1.json` is planning evidence only; it makes no T execution, Lambda, admission, or qualification claim.

Finalization is fail-closed. It requires the exact current main runtime identity and a strict `QUALIFIED_OUTPUT_ONLY` W manifest whose two function versions/configuration readbacks pass `worker_roles.load_output_role`. After that validation, it builds the local T qualification receipt from the fixed legacy synthetic witness and accepted current T01 chain, then validates the receipt and role manifest through the staged `auxiliary_roles.load_t_role` and `t_witness.validate` copies. The result is written only to a fresh directory inside this Q candidate. It never edits the canonical `auxiliary_roles.T_MANIFEST`, installs a role, dispatches a query, invokes Lambda, or grants campaign admission.

The staged loader and witness modules are byte copies from `Q/t7-w-output-role-operator-map-integration-v2/staged/python/`. Local tests use a synthetic temporary fixture for the loader contract and do not count as qualification evidence.
