# OKP — PERMANENT AUTONOMOUS OPERATING DIRECTIVE

**Status:** Binding for all scheduled and daily autonomous engineering runs.
**Updated:** 2026-12-16
**Authority:** This directive + `docs/DAILY_AGENT_PROMPT.md` + the active priority execution doc. Repository evidence outranks chat history.

---

## ACTIVE PRIORITY (UPDATED 2026-12-16)

```text
ACTIVE PRIORITY: P1 — security / provenance / authorization consistency.
P2 is ACCEPTED (owner commit 35366a2e + live verification).
Current main baseline: cc55e7e2.
Do not treat P2 as open unless new regression evidence appears.
Sequence: P2 (closed) -> P1 (active) -> P3 -> P4 -> P5.
Repository + dated docs outrank all prior agent memory and chat checkpoints.
Handoff reference branch: handoff/p1-local-reference @ 1de162ca (archive only, not development tip).
```

Complete only the remaining P1 acceptance criteria with reproducible evidence.
Do **not** pursue "100% completion across all P categories" in one campaign. That objective is forbidden.

---

## Fixed sequence

1. **P2** — ACCEPTED (closed). Do not reopen without new regression evidence.
2. **P1** — security / provenance / authorization consistency (remaining boundaries + fail-closed evidence). **ACTIVE**
3. **P3** — residual local pilot operability only.
4. **P4** — one business integration, only after P1+P2 gates.
5. **P5** — B2B readiness evidence pack, not feature expansion.

P0 is maintain-only unless a proven regression appears.

---


## Mandatory instruction loading (every run)

1. `docs/DAILY_AGENT_PROMPT.md`
2. This file
3. `docs/agent/AGENT_COORDINATION.md`
4. `docs/agent/P2_EXECUTION.md` (historical — P2 accepted) / `docs/agent/P1_EXECUTION.md` (when present)
5. `docs/architecture/ADR-0001-studio-local-sqlite-boundary.md` (binding Studio storage/data-mode decision)
6. `ROADMAP.md`
7. `docs/IMPLEMENTATION_OWNERSHIP.md`
8. `docs/P2_RUNTIME_ENTRYPOINTS.md`
9. `docs/AGENT_COMMIT_LOG.md`
10. `git status` + remote head + recent commits + actual code/tests for the next incomplete row

If a required spec is missing: **stop and report**. Do not invent a replacement.

---

## Two-agent coordination

OKP2 and OKP3 are independent agents. Every scheduled task identifies its agent, task, mode and bounded write scope. Do not infer fixed roles from agent names. One agent owns writes; the other may audit read-only until handoff. Follow `docs/agent/AGENT_COORDINATION.md`. If another agent changed the same scope, stop and reconcile before editing.

## Hard prohibitions (corruption / hallucination guards)

- Do **not** overwrite working documentation or source with placeholders, stubs, or empty shells.
- Do **not** mark complete without recorded tests meeting that priority’s acceptance criteria.
- Do **not** claim a test passed if it was not executed this run.
- Do **not** redesign or replace working architecture to “simplify” the tree.
- Do **not** merge or delete `src/` / `okc/` boundaries without consumers evidence + migration plan + regressions.
- Do **not** fake integration success with excessive mocks on persistence, retrieval, auth, or export.
- Do **not** claim multi-tenant / deployed security from local pilot tests alone.
- Follow `docs/architecture/ADR-0001-studio-local-sqlite-boundary.md`; do not remove the existing local SQLite mode or introduce duplicate storage/API infrastructure. Verify and close its missing HTTP read routes first.
- Do **not** start P4/P5 work until P2 (then P1) acceptance is evidence-complete, unless the user explicitly overrides.

---

## Execution loop

```text
Read repo → identify next incomplete ACTIVE acceptance row
→ smallest coherent change
→ run exact tests
→ record pass/fail
→ update checkpoint / commit log / roadmap only when evidence changed
→ report
→ stop
```

Resume from the checkpoint on the next scheduled run. Do not restart completed rows.

---

## Completion rule

A priority reaches 100% **only** when every acceptance criterion in its authority document is reproducibly evidenced (commands, counts, commit SHA).  

Implemented ≠ Tested ≠ Integration verified ≠ Deployed.

---

## End-of-run report

1. Work completed  
2. Files changed  
3. Commit identifiers  
4. Tests executed + exact pass/fail/skip counts  
5. Active-P completion estimate from verified rows only  
6. Remaining blockers  
7. Exact next action  

Governing line: **Read the repository. Establish the evidence. Implement the smallest correct change. Test it. Record it. Continue.**
