# Additive native model population command, staged only

After separately reviewed installation and all normal qualification/admission, the implemented command is:

```sh
python3 -B python/campaign.py model-inputs4 --manifest evidence/model-input-bindings/discovery.json
```

The same command accepts an auxiliary spec with block auxiliary and the exact required auxiliary_manifest. There is no fit, worker dispatch or new gate publication. Campaign.main owns the genuine campaign lock once; operations_hook calls the private locked producer body. Standalone native_assemble remains a public API that acquires its own lock.

A spec is a JSON object with exactly schema=NATIVE_MODEL_POPULATION_BINDING_V1, evidence_mode=NATIVE_CAPTURE, block (discovery or auxiliary), artifacts, catalog_sha256, campaign_id, target_boundary, repetitions, attempt_inputs and output. Auxiliary additionally requires auxiliary_manifest; discovery must omit it. artifacts includes ledger, mapping, admission, source_freeze and protocol exact {path,bytes,sha256} references. attempt_inputs contains EVERY dispatch ID, including excluded/failure attempts, with original request, identity_artifacts, issuer_inputs and optional bound_evidence_refs/archive_index. Their exact native issuer contracts are unchanged. output is a relative new-directory manifest path. No synthetic placeholder spec is operationally valid.

Auxiliary_manifest has exactly scope=T_OPERATOR_TARGETS_ONLY, parent_main_identity, related_query_ids and artifacts with exact T_role/T_parent_validation/T_catalog/T_descriptors/W_role refs. The producer derives strict role context internally and requires the qualified output-only W parent; caller cannot substitute an auxiliary context.

The operation requires freeze-source, build, qualification, operator-mapping, selected block and platform-selected-block gates plus full source verification. It constructs verified_main_store and the catalog internally. Existing native authority/issuer validation checks supplied admission, archived source/protocol/identities, exact ledger/export population and complete attempt sets. The binding spec and all recursively embedded refs are checked before production and again afterward; spec symlinks/protected paths and explicit synthetic mode are rejected. Existing exclusive output-directory and immutable manifest writes remain authoritative. No confirmation/reserve population is supported.

V1 is preserved. Only five files differ from V1: campaign.py, operations_hook.py, population.py, adapter-pins.json and finite61 contract. All 64 candidate files remain, original 16-change composition retained. Issuer pins are unchanged because they do not pin these changed files; every existing pin and all61 managed hashes are renewed/checked against final candidate bytes. No review pointer or future source/build/gate hashes are invented. Installed before-images remain in V1's immutable inventory; V2 adds exact V1 before-images and diffs.

Tests: final command suite7 tests action52aa4a38b42440d38f037da6943ad248; complete-population fixture suite7 tests action7d4c171eecea485289a99f83816fb089. Earlier command6-test actiond8cbab00530a44c89d53ea1d1cd54b18 is retained; final adds spec-symlink rejection. Tests use mocked native seams and synthetic assembler fixtures, not native evidence or fitted populations. Real native authority integration, full qualification, genuine finite61 review/pointer, installation transaction and actual command execution remain pending. No active source/AWS/gates/ACK/data fits/reserve contents were changed or opened.
