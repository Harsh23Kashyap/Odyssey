# Hosted Phase B raw ZIP retention candidate

This inactive candidate retains only run `42063855841`, artifact `13433480090`, with pinned head, name, size, and GitHub artifact digest. The hosted script checks GitHub run and artifact metadata, downloads and hashes the whole ZIP (cap 256 MiB), conditionally PUTs the raw ZIP to the exact campaign result key, and verifies a full S3 GET against the PUT identity and pinned hash. It also extracts only bounded JSON/log/text members into the short lived metadata artifact; selected content is capped at 2 MiB total and 512 KiB per member.

The workflow has `actions: read` and `contents: read` only, runs on the pinned project branch, and has a 20 minute job cap. It uses two root supplied presigned URL secrets, with no AWS credentials on the runner. The GitHub run being retained ended with `conclusion=failure`; retaining its diagnostic artifact does not indicate Phase B passed. The raw artifact remains whole in S3. This package contains no root review and cannot run until the root creates and pins `root-review-v1.json` and the review SHA variable.

No job or S3 action was run while preparing this candidate.
