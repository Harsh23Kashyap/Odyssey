# Root runbook after the reviewed seven-operation source repair

SOURCE-ONLY audit of existing command bodies. No command below was executed, no futureidentity/approval generated, no SDK/validator/operational lock/cache or reserve body accessed. Actual proof/context/install remains owned by root. Preserve allfailedreceipts. ROOT below is the actual capture-v10 directory; PY is the already qualified interpreter/environment, not a newly invented Python install. Commands are sequential and require their actual successfulnative receipts/gates, not process exit alone.

## 1. Finish actual proof and exact install first

Use the currently running genuine V3proof onlyif its terminal/action/logs/result, twofreshfullmaps/ZIP/endchecks allpass. Obtain actualgenuine descriptor and newlyreviewed protected6payload+pointer7context. Apply only the reviewed seven targets. Preserve STOP, noACK, settled chargedledger/caps and alloldsource artifacts. Do not run ordinaryoldfreeze verify_sources duringpartiallyinstalled source or calloldhardpinned wrappers asproof. No deploy/query belongs to this localinstall step.

## 2. Prepare is idempotent validation, not authorization to mutate native inputs

Inspect campaign.prepare (`python/campaign.py:280–300`): catalog() is compared with existingconfig/workloads.json after excluding catalog_sha256; mismatch raises WORKLOAD_CATALOG_DIFFERS_FROM_SOURCE. It does NOT supersede an existingcatalog/config/SQL. It calls atomic_create_json for each order and attempt-plan. actions.atomic_create rejects existingdifferentbytes rather than silentlyoverwriting. Before command, bind exact campaign/workloads/SQL/dataset/toolchain/currentorders/budget-plan beforeimages; expected existingbytes mustremainidentical afterward. If mismatch, STOP; do not delete/regeneratefile to makepreparepass. Missingorder creation changesinputs and requires review before adopting it. Candidate7ops do not authorize such mutations.

Use existingnormal native commands from ROOT:

```sh
PY -B python/campaign.py prepare --root ROOT
PY -B python/campaign.py references --root ROOT
RUST_TEST_THREADS=1 PY -B python/campaign.py verify-local --root ROOT
PY -B python/campaign.py freeze-source --root ROOT
PY -B python/campaign.py build --root ROOT --reuse-identical-worker
```

references requiresactualpreparegate. Its existing20reference coverage reuse path checks exactquery/SFname/status/hash and refuses partialcoverage rather than silentlyregenerating. verify-local requiresreferences and runs allPython/Rusttests plussourceidentity output; serialRusttest execution is the alreadyused scheduling control, not changedtestsemantics. require_verified_sources compares thecomplete currentidentity againstthissuccessfulreceipt beforefreeze/build. Build calls freeze_sources again and only reusespriorworker under strictnativeinputs/toolchain/profile/artifactidentitychecks. Retain reused-worker check/manifest and freshnativeactionterminal. Ifnativeidentity/ZIP/layer drift, thiscontroller-onlyroute is blocked; never force reuse. Sourcefreeze/buildSHAs must be obtained from actualoutput, not thisrunbook.

## 3. Canonical V10 BEFORE launch/input-renewal

The newcurrentcontroller/source64contract are separatelybound fromgeneric8e andcal4e deployedruntime. CanonicalrenewalV10 requiresactualsevenopinstallationActionReceipt andexactV3inventory/contract. It preserves currentc806/1613rows and appends5actualpostfreeze snapshots+proof (6), not7. Real effectivedelta count/hash isderivedfromactualcompatibility bridge.

```sh
PY -B evidence/qualification/calibration-epoch-canonical-renewal-v10/prepare_plan.py --output-directory NEW_CONTEXT_DIRECTORY --installation-action ACTUAL_INSTALL_ACTION_ID
```

Root separatelyreviews actualproposedplan and issues reviewedplan status onlyaftercheckingactualbytes/arity/history. Then use actual reviewedplanpath/SHA:

```sh
PY -B evidence/qualification/calibration-epoch-canonical-renewal-v10/prepare_epoch_renewal.py --plan ACTUAL_PLAN --plan-sha256 ACTUAL_SHA --verify-stage
PY -B evidence/qualification/calibration-epoch-canonical-renewal-v10/prepare_epoch_renewal.py --plan ACTUAL_PLAN --plan-sha256 ACTUAL_SHA --verify-postfreeze RECEIPT_PATH PROOF_PATH QUALIFICATION_PATH
PY -B evidence/qualification/calibration-epoch-canonical-renewal-v10/prepare_epoch_renewal.py --plan ACTUAL_PLAN --plan-sha256 ACTUAL_SHA --prepare-candidate ACTUAL_PROOF NEW_CANDIDATE
PY -B evidence/qualification/calibration-epoch-canonical-renewal-v10/issue_epoch_qualification.py --candidate NEW_CANDIDATE --validate-disposable --write-review-template NEW_PENDING_REVIEW
```

Distinctactualrootissuancereview then uses existing `--issue REVIEW REVIEW_SHA256 ACTION_DIR`; do not treat thependingtemplate asapproval. Actualproof/receipt paths mustbenewexclusive paths. This isa fullfreshpostfreezeproof, not reuseofhistoricalprojectedequality. Canonical alone is NOTmainadmission.

## 4. Gate graph: invalidate by actual input bindings, renew honestly

`campaign.require_gate:201–235` verifiesactualterminalSHA/status/config and EVERY receiptinput+outputbytes. Platform additionallyrequirescurrentledgerbinding and terminal_full_block. Thus affectedgates are determined by actualreceipts, not an assertedfixed14greenlist. No gatepointerdeletion/copiedsuccess.

| Required chain | Existing path / action |
|---|---|
| prepare→references→verify-local→freeze-source→build | Normalfivecommands above; preservemutabilitylimits. |
| canonical allocation + build + forecast + inputs +input-heads | launch_preconditions:685–716 enforces these; currentforecastrequestbound15584 andtimestamp/price sources remainrequired. Normal `campaign.py forecast --root ROOT --output evidence/budget/launch-forecast.json` onlywithgenuinecurrentprice policy; no guessedcost. |
| inputs/input-heads | Existingoffline renewalV5 preservesoriginal32fullGET/HEADproofs, notnewGET claims. Afternewcanonical: `.../calibration-epoch-input-renewal-v5/prepare_pins.py --output evidence/qualification/calibration-input-contexts/NEW/pins.json`; inspect `renew.py --pins ACTUAL --pins-sha256 SHA`; distinctactualpins/toolreview then `--apply-inputs --review ACTUAL_REVIEW`. prepare_pins derivesactualsource/build/module refs; it is not hardpinned68bf, so no automaticcodesuccessor needed. Actualnativevalidators maystillrefuse. |
| deploy | Normalgeneric `campaign.py deploy --root ROOT` adopts/validatespublishedgeneric8e/223b throughcurrentfinitebridge; it is a cloudcommand, rootonlyafteralladmission gates. DO NOT use --deployment-purpose calibration: that meansfreshcalibrationepochcreation. Existingcalibration4e/227bfunctions/epoch remainpinned; separately reviewedcurrentbridge/equivalence required fornewcontroller. No newfunctiondispatch inferred. |
| readiness→stress | Existingzero-dispatch-renewalV4 derivesactualsplitcontext, not68bfhardpins: `renew_zero.py --prepare-pins` emitscandidateJSON; saveexactstdoutasnewpins, separateactualpins/toolreview, then actual `--block readiness --pins ACTUAL --pins-sha SHA --apply --review REVIEW` andstress likewise. It requiresgenuinedeploybridge/index andactualnativezero-work; persistsresultbeforerefusal. Noquery/auditorsession entrypoints, noledgerdelta. Existing40readiness and14+2stresscohorts mustremaincomplete; don't turncapexhaustion intoinstrumentationqualification. |
| platform-readiness/platform-stress | Normal `campaign.py platform --root ROOT --block readiness` thenstress; originalrawtelemetry/fullcollector checks andledgerbindings retained. These are cloudreads androotonly. |
| operator-mapping | Normal `campaign.py operator-mapping --root ROOT`; requiresreadiness, exportsactualscientificallyeligibleparitymatchedrows andpinnedmetrics source; noquery. |
| currentcalibration nativegate +platform-calibration | Newcurrentcontrollerbridge mustadmitretained4e epoch withfullnativeidentity/equivalence; use reviewedzeronewcall/nativecompletion route onlyafterexactactualcontextreview. Normalcalibration entry consults STOP: do NOTcreateACKorinvoke merelytogetagate. ExistingcalibrationV5runner hardpins9b75/context andmustnotbereused aftersourcechange. Source-onlypin successor/newactualsubject requiredifneeded. Correctedplatformcollector `campaign.py platform --root ROOT --block calibration` rerunsactualreadsofallunchangedsettledattempts; noENVfake/IDdrop/REPORT→runtimeDone promotion. |
| overhead/faults→theirplatform→qualification | Oldoverhead/faultV3 context-pins exact68bf/628/9b75 andrunner mustremainimmutable. Create reviewedpin-onlysuccessor AFTERactualnewsource/build/controller identities, preservinggeneric8e/223b +15realnativegatechecks/exactSTOPACKtransaction/budgets. Actualnewsubject/rootreview beforeanyquery. Platformnormalcommands foreachblock; then `campaign.py qualification --root ROOT` requiresnative+platform gatesforallreadiness/stress/calibration/overhead/faults plusoperator-mapping. |

Order genericdeploy/readiness/stress/platform/operator relativecalibration is fixedbyactualnativepreconditions, notparallelblindexecution. Zero-toolprepare_pins uses calibrationRuntimeContext4e forcontroller/nativeequivalence while native readiness/stress ordinaryrun_block resolvesgeneric8e; bothidentities appearseparately. Preserve that distinction. Ifnewdeployreceipt no longer matcheszero-tool expectedcontrollerbridge, stopandreviewexactmetadata; no inventedreceipt.

## 5. Scientific boundary and later main

Calibration47successfulcells +1cap-exhausted/incompletecell is not48complete. Existingcharged Q6cap8 and2retainedcannotbeexpanded/relabelled. Native terminalfullblock mayrepresentconfiguredterminalexhaustion, while source/cohort/report mustpreservetheexcluded/incompletecell. No claimthisrunbook fixes oldallocationfault or suppliesmissingthirdsuccess. Actualqualify_capture determinesacceptability; anymissingreadiness/stress/instrumentationthreshold remainsblocking. Actualcalibration carry/newcurrentIDs/outcomes/charges remainfullledgerprovenance;4e runtimeisneverrelabelednewcontroller.

AuxpromotionV4directpinscontroller e97 butnotplatformmodule, so noextraautomaticpinchangeforplatformalone; its strictgeneric8eW/Tloaders/fullconfig/readback/rootreview/twotargettransaction stillrequireactualnewqualifiedsourcecontext. Oncegenuineauxiliary/platform/qualification/model-inputadmission pass, plannedmain/model-inputs4 flowproceedsnormally. No source-onlyreview licensescloud. Allapprovedfull-plan equations/populations/trace detail/budgets remainrequired.

Audit sourcepaths: python/campaign.py prepare280, require_gate201, verify_local397, build440, launch685, qualify818, dispatch999+, parser1230; actions.atomic_create29; zeroV4renew_zero.py38–146; inputV5prepare_pins.py18–35; canonicalV10prepare_plan/prepare_epoch_renewal/issue_epoch_qualification; overheadV3context-pins.json. Existinghistoricalreceipts are evidence, neverrelabellednewsourceproof. ThisoneMarkdown is externallylinkable; journalwasnotmodified.
