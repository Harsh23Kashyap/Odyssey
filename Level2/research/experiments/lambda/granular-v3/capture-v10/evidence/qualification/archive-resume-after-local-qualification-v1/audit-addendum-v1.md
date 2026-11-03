## Read-only audit addendum

The raw writers' UUID destination keys are a documented limitation, not a plan blocker. The plan requires unique campaign keys and conditional writes; it does not require preselected raw destination keys. The independently reviewed raw manifests and reviews pin the writer, source inventory, and fixed namespace.

At execution, each writer must retain the actual generated key in its terminal archive proof. The assembler must validate that key against the reviewed namespace, run ID, and manifest SHA, then freeze that candidate and obtain an independent review before qualification. No AWS operation or plan, writer, or review mutation is authorized by this addendum.

This clarification supplements the read-only audit receipt `b3e58976bb01487e9931dd1f0fad653a`; it does not change the frozen plan.
