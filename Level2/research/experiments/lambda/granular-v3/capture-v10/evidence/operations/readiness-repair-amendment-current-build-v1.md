# Proposed bounded readiness repair amendment

Status: OWNER APPROVED — direct reply: "Approve two additional attempts".

The repaired build now passed exact x86 Q3/Q9, full certificate-store pressure and six-case protocol checks. Local readiness receipt was promoted by action dc93dfb2661048d3b5fa3b467173ecb8; canonical SHA-256 629444ca6720f3bd5a3340987f5ea7eb36d9bd8407ee99a69f4d97d0d637c310.

The original Q3-sf2-m10240-n1 readiness cell has used both allowed attempts. They remain failed/incomplete historical observations and remain charged. Request at most TWO additional attempts for this exact cell using the newly qualified source freeze 4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0 and build manifest 7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a. This changes only that cell ceiling from two to four lifetime dispatches. All other readiness cells retain their existing limits. Shared readiness ceiling stays 181 and global ceiling stays 15,584. No refunds, resets, hidden smoke attempts, reserve access or main campaign admission.

The approved exception is being implemented and verified as frozen controller-only policy data. Dispatch remains blocked until that verification and all normal authentication, source/build, input, forecast, qualification, deployment, prefix-review, storage and pending-attempt gates pass. The amendment does not guarantee success or authorize unlimited retries.
