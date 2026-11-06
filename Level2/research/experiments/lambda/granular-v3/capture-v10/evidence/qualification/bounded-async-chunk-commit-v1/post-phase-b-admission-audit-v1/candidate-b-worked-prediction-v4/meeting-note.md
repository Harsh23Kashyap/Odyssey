# Historical v2 Candidate B pre-execution replay

This is a worked replay of the archived historical Candidate B prediction, saved before collection for one successful Q3/SF10 confirmation attempt. The replay is performed now. It is not a current v3 prediction, and does not establish that the prediction preceded or drove a resource-selection choice or Lambda invocation.

Current campaign ID: lambda-granular-v3-capture-r10 (artifact/provenance namespace only). Historical model campaign ID: lambda-model-v2.

## Source and recovery

The source observation is confirmation ledger line 26, cell Q3-sf10-m6144-n2, attempt 821a8229-885e-4026-9ca1-37704dd7cf89, request 85adfcd5-e8d1-4f7b-ae4c-4afffaa48c17. Its raw ledger SHA-256 is 92c4f721fdcf60c615a8b0fc566bea5c1ac4c8c501f9d11506b9cc8c29ce477b; the selected line hash including newline is 21a44cd6f0437b3d15bef67dab0e28069f6edc30a6dd86025cead489b6d8525c.

The exact per-attempt pre-execution body was separately recovered and verified: /Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/meeting-example-root-review-v1/historical-q3-sf10-preexecution.json, 5807 bytes, SHA-256 6a608ed81927cf22a5153ab84c505140a789e14b1acffb80db4a865944fa0644. Recovery receipt: /Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/meeting-example-root-review-v1/historical-q3-sf10-preexecution-recovery.json, SHA-256 bf608c4c38d45b2f509ac75f33b7f74f3f9803cf631868b841e1121003bb9fc9. The snapshot feature map exactly matches the completed observation feature map.

The frozen historical model bundle is schema version 2, FROZEN, selected candidate B, SHA-256 626311e4ebee4bb9b148470b50427457a70e6eba75dfde7459eec0b56b308c73. The pinned adapter SHA-256 is 14aec48587a3e5eb649fec6d4c709190a638877a3dcf97b8fbafb4b7feb11343. The replay is offline and reads only these local files; the prior S3 GET is documented by the separate recovery receipt.

## Candidate B formula

For each ordered feature, the frozen transform is applied, then the value is standardized as (transformed - mean) / std and multiplied by the stored coefficient. The score starts from the intercept and adds each contribution in stored feature order. The stage prediction is max(0, expm1(clamp(score, -20, 700))) nanoseconds. The handler prediction is the sum of fetch, execution, and other sequential stages.

### fetch stage

Target: fetch_ns; target transform: log1p_ns; alpha: 0.1; intercept: 23.07575523902767.

| # | Feature/source | Transform | Raw value | Transformed | Mean | Std | Coefficient | Standardized | Contribution | Score after term |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | input_bytes / input_bytes | log1p | 3362647739 | 21.93599451845561 | 20.687025971431535 | 0.924943873912203 | 1.0668707386609249 | 1.3503182001101952 | 1.4406149755788544 | 24.516370214606525 |
| 2 | object_count / object_count | identity | 3 | 3.0 | 3.3333333333333335 | 2.0548046676563256 | -0.0353883709221092 | -0.1622214211307626 | 0.005740751822487109 | 24.52211096642901 |
| 3 | memory_mb / memory_mb | identity | 6144 | 6144.0 | 5306.25 | 3261.430849719184 | -0.002809916666794498 | 0.256865786399283 | -0.0007217714543326207 | 24.521389194974677 |

Unclipped score: 24.521389194974677; clipped score: 24.521389194974677; replay: 44617375038.06078 ns; archived pre-execution value: 44617375038.060776 ns; delta: 7.62939453125e-06 ns.

### execution stage

Target: execution_ns; target transform: log1p_ns; alpha: 0.01; intercept: 21.257748086713065.

| # | Feature/source | Transform | Raw value | Transformed | Mean | Std | Coefficient | Standardized | Contribution | Score after term |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | input_bytes / input_bytes | log1p | 3362647739 | 21.93599451845561 | 20.627928448593874 | 0.9158889145240041 | -5.773097374553779 | 1.4281929272411293 | -8.24509683861204 | 13.012651248101024 |
| 2 | input_rows / input_rows | log1p | 76486052 | 18.152618968450106 | 16.902147976937943 | 0.8794080900448493 | 6.758755173541948 | 1.4219461995720208 | 9.610586232855708 | 22.623237480956732 |
| 3 | scans / scans | identity | 3 | 3.0 | 2.9808917197452227 | 1.910318403378906 | 0.13189644377831475 | 0.010002667733807733 | 0.0013193163023853347 | 22.624556797259118 |
| 4 | joins / joins | identity | 2 | 2.0 | 1.980891719745223 | 1.910318403378906 | 0.13189644378975338 | 0.010002667733807617 | 0.001319316302499736 | 22.625876113561617 |
| 5 | sorts / sorts | identity | 1 | 1.0 | 0.7961783439490446 | 0.40283791849278744 | -0.041775311310638615 | 0.5059644256269402 | -0.021136821392673887 | 22.604739292168944 |
| 6 | aggregates / aggregates | identity | 2 | 2.0 | 1.7707006369426752 | 0.8436545574419587 | 1.10168365609414 | 0.2717929525001114 | 0.29942985361094365 | 22.90416914577989 |
| 7 | repartitions / repartitions | identity | 5 | 5.0 | 1.9363057324840764 | 3.1434524584852475 | -0.007328659915798878 | 0.9746271998629947 | -0.007142711292483232 | 22.897026434487405 |
| 8 | projected_column_fraction / projected_column_fraction | identity | 0.30303030303030304 | 0.30303030303030304 | 0.3088874970949594 | 0.0794448274796225 | 0.6932997617218609 | -0.07372656282951472 | -0.05111460844227436 | 22.845911826045132 |
| 9 | memory_mb / memory_mb | identity | 6144 | 6144.0 | 5365.541401273886 | 3262.741718581364 | -0.16665986687787496 | 0.23859032245573739 | -0.039763431378822454 | 22.80614839466631 |
| 10 | target_partitions / target_partitions | identity | 2 | 2.0 | 1.4968152866242037 | 0.49998985749784336 | -0.9230741816989099 | 1.0063898413738657 | -0.9289724792962768 | 21.87717591537003 |

Unclipped score: 21.87717591537003; clipped score: 21.87717591537003; replay: 3170565864.4934616 ns; archived pre-execution value: 3170565864.493394 ns; delta: 6.771087646484375e-05 ns.

### other_sequential_stages stage

Target: other_ns; target transform: log1p_ns; alpha: 10; intercept: 22.205689060649917.

| # | Feature/source | Transform | Raw value | Transformed | Mean | Std | Coefficient | Standardized | Contribution | Score after term |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | input_bytes / input_bytes | log1p | 3362647739 | 21.93599451845561 | 20.627928448593874 | 0.9158889145240041 | 0.4632363023070025 | 1.4281929272411293 | 0.6615908105961946 | 22.86727987124611 |
| 2 | input_rows / input_rows | log1p | 76486052 | 18.152618968450106 | 16.902147976937943 | 0.8794080900448493 | 0.4657012145387168 | 1.4219461995720208 | 0.6622020721494027 | 23.529481943395513 |
| 3 | object_count / object_count | identity | 3 | 3.0 | 2.7961783439490446 | 1.85024995213914 | 0.03290858220113235 | 0.11015898463627029 | 0.0036251760010959765 | 23.53310711939661 |
| 4 | memory_mb / memory_mb | identity | 6144 | 6144.0 | 5365.541401273886 | 3262.741718581364 | -0.08359223150106497 | 0.23859032245573739 | -0.01994429746863374 | 23.513162821927978 |
| 5 | target_partitions / target_partitions | identity | 2 | 2.0 | 1.4968152866242037 | 0.49998985749784336 | 0.006566194639233746 | 1.0063898413738657 | 0.006608151581408377 | 23.519770973509385 |

Unclipped score: 23.519770973509385; clipped score: 23.519770973509385; replay: 16387275286.50702 ns; archived pre-execution value: 16387275286.50702 ns; delta: 0.0 ns.

## Replay and archived values

| Stage | Offline adapter replay (ns) | Archived snapshot value (ns) | Replay minus archived (ns) |
|---|---:|---:|---:|
| fetch | 44617375038.06078 | 44617375038.060776 | 7.62939453125e-06 |
| execution | 3170565864.4934616 | 3170565864.493394 | 6.771087646484375e-05 |
| other sequential stages | 16387275286.50702 | 16387275286.50702 | 0.0 |
| handler total | 64175216189.061264 | 64175216189.06119 | 7.62939453125e-05 |

The maximum absolute floating-point delta is 7.62939453125e-05 ns, below the verifier's 0.0001 ns bound. The replay is not bit-exact. The exact archived snapshot value remains authoritative. The observed historical handler total was 65041761987 ns; this one-row comparison is not a model-selection or campaign-level accuracy result.

## Scope

This is a historical v2 pre-execution prediction replay only. It is not evidence that Candidate B selected a memory setting or preceded a resource-selection action. The current campaign ID above identifies where this note is stored, not which campaign produced the model or prediction.
