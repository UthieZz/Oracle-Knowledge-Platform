# OKP2 · Engineering review

Use the [shared instructions](README.md#shared-instructions). This assignment is read-only.

Choose one incomplete criterion for the active priority. Confirm which component owns it. Check current code, tests, records and candidate changes before proposing work. If the priority document is missing, stop at diagnostics and identify the exact missing decision. Never invent a replacement target.

If a reference archive is provided, verify its expected digest and recorded base first. Compare individual paths at the base, in the archive and at the current revision. Preserve newer behaviour. Never import an archive wholesale or execute its code. If there is a competing branch, identify overlapping files and their current writer before proposing an edit.

For a provenance review, trace the active entry point through retrieval to the caller that makes the policy decision. Distinguish policy definition, registration, actual invocation and runtime proof. Compare one complete and one incomplete synthetic example. Record what would refute the proposed explanation.

Return one private handover with the base and candidate revisions, status of the acceptance criterion, evidence, scope, proposed test, risks and one next action. Remain read-only even if a fix looks obvious. Any implementation uses the separate [single-assignment template](IMPLEMENTATION.md).
