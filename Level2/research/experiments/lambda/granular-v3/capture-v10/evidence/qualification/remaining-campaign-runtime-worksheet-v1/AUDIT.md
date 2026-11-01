# Remaining campaign runtime worksheet — known parts only

No completion percentage or defensible total ETA is available. No SDK/Invoke/source/gate/lock action was performed. Only readiness/stress/calibration ordinary saved ledgers and their own request metadata were read. No discovery, confirmation or reserve ledger/body was opened. Public futurematrix config and existingapprovedforecastmetadata were read; the underlying historicalforecast ledger was not opened.

## Public no-failure remaining plan

| Phase | Cells | Conditioning + retained per cell | Calls |
|---|---:|---:|---:|
| overhead | 320 | 2 + 3 | 1600 |
| faults | 16 | 0 + 1 | 16 |
| auxiliary | 124 | 2 + 3 | 620 |
| discovery | 160 | 2 + 10 | 1920 |
| confirmation | 160 | 2 + 10 | 1920 |
| reserve | 160 | 2 + 10 | 1920 |

Total7,996 calls is the no-failure plan from publicconfig for phases notyetqualified/collected accordingtoparentcontext, not a fresh heldout-ledger check. It includes allconditioning:1,600overhead+16faults+620auxiliary+5,760main calls (threeindependent160-cell blocks at12each). Configured caps/shared/global allocations remainhardguards; capmaxima are not extradispatchpermission or guaranteedscientificcompletion. Requiredqualification, model freeze/refit/evaluation/archive/report/replay and pauses add work outside this invocation count.

## Observed saved durations, current worker8c5, eligible records

| Sample | Eligible timing records / distinct cells | Application median / p90 seconds | SDK roundtrip median / p90 seconds |
|---|---:|---:|---:|
| readiness | 41 / 40 | 29.10 / 77.22 | 33.57 / 82.77 |
| stress | 14 / 14 | 11.27 / 110.86 | 20.39 / 115.95 |
| calibration | 262 / 48 | 12.48 / 62.14 | 16.67 / 67.41 |

Readiness41matching-worker eligible timing records cover40distinct10,240MBcells; repeatedrecordisnotanextracompletecell andthisisnotarecomputednativeacceptedcohort. Stress14eligiblecellsare1,769MB;fourineligibleoutcomes(twoinfeasiblecells with attempts)arepreserved, notzero-duration successes. Calibration262eligibletimingrecordscover48transfercells/allfourmemorysettings; ALL263calibrationOUTCOMErequests sayfetch_only, so noneisafullqueryexecutionestimate. TwoRESOLUTIONcharges have no executionduration andarenotzero-filled. Historicaldifferentworker readiness records are excluded. Conditioning andretainedrecords areincludedas saved actualwallobservations; these areNOTqualified10-retainedcellmeanestimates.

The application total uses savedmodel_stages_ns.handler_ns (the existingcomplete application-future boundary, including finalization suffix); the legacyhandler prefix alone understates it. Application excludes SDKtransport, postresponsefullGET/auditor/controllerarchive work. SDKroundtrip includes invoke+payload drain butexcludes preflight andpostsettlement. Finalization suffix is alreadyinsideapplication; itmustnotbeaddedtwice. P90isnearest-rankdescriptive, notuncertaintyinterval.

## Conditional known-part projection

54measuredfull-querycells comprise40high-memoryreadiness+14low-memorystress. Reusing eachobservedper-cellmedian for12calls in eachofthreefuturemainphases (1,944calls) gives19.73applicationhours or22.38SDKroundtriphours. This is a conditional reuse illustration, NOT a measuredfuturetotal orstatistical lowerbound. 106of160maincells (3,816futuremaincalls), includingintermediatememory/full-scale lowmemorycases, remainunmeasured bythispermittedR10evidence. Lowmemoryfailures mayrequire cap-exhaustion/feasibilityreview; donotassume everycellcanreach10retained. Overhead traced/off behavior,124T/Wauxiliarycells and16controlledfaults have no equivalenttimingcoveragehere.

A transparent algebraic scenario is:

`22.38 h + 3816 × u_main / 3600 + 2236 × u_qualification_aux / 3600 + B × s_setup / 3600 + post-SDK archive/audit hours + failures/retries/modeling/qualification/pauses`

Unknownmeans `u_main`, `u_qualification_aux` andactualpostSDKcadence are intentionallynotfilled with readinessmedians. Existingapprovedhistoricforecast219.66h/approximately220h is an old-v2 scenario anchor, with900sfallbackfor140aux/faultcells; itexcludesnewtracing/engineering/pauses andisNOTupdatedtotalETA.

## Sensitivities, explicitly assumptions

An extra10/60/300seconds of OUTSIDE-SDK postwork per7,996calls adds22.21/133.27/666.33hours. These are arithmetic sensitivities, notobserveduploadtimes; donotaddalreadyincludedfinalization/uploadwork. At a hypothetical160operations,5/15/30minutes setup adds13.33/40/80hours. Actualoperationcount dependsblocklimits, failures, pauses andclosedguards; calibration50-limit isnotglobal. Source recurrenceaudit shows costlynative-map scans atnoncaloperationstart, noteachquery, whereas freshbudget/cache/archive/auditorchecks stillrunperattempt.

## Journal-ready statement

The publicremaining no-failure matrix is7,996calls includingconditioning, but a defensiblecalendarETAremainspendingqualification. CurrentR10savedfull-queryevidence covers54of160cells; conditionalreuseofthosecells aloneaccountsforabout22.4SDKhours acrossfuturemainblocks, while106cells, T/Wruntime, tracingoverhead andpostSDKarchive/auditorcadence areunknown. Fetch-onlycalibrationcannotstandinforqueryruntime. The earlierapproximately220h forecastremainsanexplicitoldscenario, notapromise. Storage/auth/gates andlocalqualification/model/reportwork mustcompletewithoutweakeningcaps orsourcechecks.

Secondarymonitor: preservation80ca failed LoginRefreshRequired beforeperobjectSTARTED/DONE (onlyINTENT+FAILED). No localreclaim, no uploadedproofsuccess claimed; rootnotified. No restart/SDK action performedbythisaudit.
