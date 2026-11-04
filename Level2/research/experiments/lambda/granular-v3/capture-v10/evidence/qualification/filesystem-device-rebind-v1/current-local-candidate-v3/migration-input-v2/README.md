# Candidate v2 and control-v4 preparation

This package validates the current frozen candidate against the approved device transition and assembles an archive-identity evidence category. It never issues qualification, changes canonical gates, deploys, dispatches, or calls AWS.

## Candidate-v2 validation

The validator checks all eight local categories and the archive closure. The archive closure requires exactly 36 selected source-build shards, two disjoint control-v4 parts, and ten raw archive descriptors. Selected shard proofs require one complete FULL_GET with exact member coverage. Q6 remains a separate native FULL_OBJECT proof method.

The rebind is pinned to old device 16777231 and current device 16777234. Every compared source/build and old control row must preserve its content and non-device identity. Part A preserves all 433 prior control rows with only dev changed.

## Control-v4 preparation

The generator creates two local selected-row manifests plus a finite aggregate index after all selected source and raw archive proof receipts are complete. It verifies current file hashes and metadata, rejects unsafe paths and duplicate conflicts, and enforces no more than 600 files and 384 MiB in each part. It uses a unique pre-index destination key for each part and writes with exclusive creation.

The generator does not create root reviews. Root must separately issue each part's root-review.json and index.json. The review index schema is filesystem-device-rebind-control-v4-part-review-index-v1, status ROOT_REVIEWED_CONTROL_V4_PART_NOT_UPLOADED, and binds the part ID, manifest path and SHA, root review path and SHA, control index path and SHA, destination bucket and key, file count, and source bytes. These review records are external to the two control archives to avoid a self-hash cycle.

## Verification

Run the local tests through python/record_command.py. The tests use synthetic inventories for row union, path safety, digest binding, and archive proof semantics. They do not create a qualification receipt or claim a campaign gate passed.
