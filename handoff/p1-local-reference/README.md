# P1 Local Reference Handoff

Status: REFERENCE ARCHIVE NOT YET UPLOADED

The operator supplied `oracle-knowledge-platform-p1-fixed.zip` to the coordinating assistant. The archive is a 484-entry repository snapshot based on commit:

`e218296f0ffc1e188fe90cf535eec4434166478d`

Archive SHA-256:
`22211c17134bcce59b184ee6a03f21df14ba32bd336e055c192dd57673d14e79`

Archive size: 774 KiB.

The archive is not currently present in this branch. The GitHub integration used to create this branch cannot upload the binary archive as an attachment. The operator must add the ZIP at:

`handoff/p1-local-reference/oracle-knowledge-platform-p1-fixed.zip`

(or place it under `handoff/p1-local-reference/` on this branch) and push the commit.

## Agent instructions

Do not begin implementation from the earlier verbal summary alone. First confirm that the ZIP is present, verify its SHA-256 against the value above, and inspect its contents.

Treat the ZIP as a read-only reference snapshot, not as a replacement repository and not as a branch to merge wholesale into `main`.

Work one fix at a time:
1. Compare the relevant reference files with the current target branch.
2. Identify the smallest coherent change for the current task.
3. Implement only that task on a dedicated implementation branch.
4. Run targeted tests and report exact commands and results.
5. Request independent review before proceeding to the next task.
6. Do not merge to `main` without explicit approval.

Do not overwrite newer repository work with snapshot files. Reconcile each file against the current branch and preserve unrelated changes.

## Baseline

The supplied snapshot's named base commit matches the then-current `main` commit at handoff preparation. Recheck the current base before every implementation task; do not assume it has remained unchanged.
