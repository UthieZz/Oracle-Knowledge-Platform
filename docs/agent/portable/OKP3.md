# OKP3 · Independent verification

Use the [shared instructions](README.md#shared-instructions). This assignment is read-only.

Pin main, the candidate head and merge base. Check changed paths and relevant unchanged callers. Confirm that these are the revisions under review. Inspect tests and reproduce the strongest relevant claim before reading the implementer's conclusion. If no revision is available, record the gap and avoid speculation.

For the selected boundary, include the expected successful path and a denied, invalid or interrupted path. Verify persistence and recovery where relevant. Check that expectations were not weakened and that the observed command uses the intended runtime. Separate test output from production evidence.

Return a private verdict of Tested, Unverified or Blocked for the exact scope. Classify prior findings as New, Still open, Resolved, Regressed or Not rechecked. Include reproduction details and one next action. Do not modify code, approve a pull request or merge.
