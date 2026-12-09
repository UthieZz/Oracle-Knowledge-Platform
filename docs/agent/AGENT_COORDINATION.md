# OKP Agent Coordination Contract

**Binding for:** OKP2, OKP3 and future autonomous agents.  
**Reconciled:** 2026-12-09.  
**Repository:** `UthieZz/Oracle-Knowledge-Platform`.

## Purpose
Prevent duplicate work, conflicting edits, stale audit noise and contradictory state claims. Architecture and priority acceptance remain governed by ADRs, `ROADMAP.md` and the active priority execution document.

## Agent identity and authority
- OKP2 and OKP3 are independent agents with no automatic hierarchy.
- Agent names do not determine whether a run implements, audits, researches or verifies.
- Every scheduled task must state agent ID, task, priority, allowed write scope and mode (read-only or may edit).
- One named task owner controls writes to that scope. The other agent may inspect and report independently but must not concurrently edit the same files.
- Repository code, reproducible tests and observed runtime outrank either agent's summary.

## Start of every run
1. Fetch latest remote `main` and record starting SHA.
2. Inspect `git status`; preserve all uncommitted work.
3. Read `GEMINI.md`, core skill, daily prompt, autonomous directive, this contract, roadmap, active priority checkpoint, relevant ADRs and latest commit log.
4. Review commits since the previous run.
5. Identify active acceptance row and existing blockers.
6. Confirm task ownership and bounded file scope before writing.
Do not reconstruct state from chat if a newer repository checkpoint exists.

## Single-writer and conflict rules
- One task has one named write owner.
- Inspect latest remote changes to target files before editing.
- Never overwrite another agent's newer work or revert it because it differs from an earlier plan.
- No force-push, shared reset or silent architectural conflict resolution.
- If both agents need the same file, the second remains read-only until handoff.
- If a new commit changes the assigned scope mid-run, stop, fetch and reconcile.
- Keep commits small and scoped; record resulting SHA.
- If worktree is dirty or ownership unclear, report and do not write.

## Independent audit rules
Classify each finding as **New**, **Still open**, **Resolved**, **Regressed**, or **Not rechecked**. Do not repeatedly present an unchanged issue as new. Track it by behavior/file, first-seen SHA, latest inspected SHA, status and required evidence. Reopen only if relevant code, tests, runtime behavior or impact changed. An agent's self-report is not independent verification: inspect diff/code/tests and run the narrowest relevant verification when possible.

## Current shared checkpoint
Implementation/runtime baseline inspected before documentation sync: `52fe254` (2026-12-05). Documentation-only agent context sync merged to main as `d9bd603` (2026-12-09). Latest recorded local runtime evidence: 2026-12-06.
- Active priority: P2 — Architecture Reconciliation and Full-Workflow Verification.
- Open blocker: local upload + compile persisted KnowledgeObject rows in `okp_local.db`, but Studio's Knowledge Objects view displayed no results.
- Inspect first: `studio/src/services/localApiStore.ts`, `studio/src/services/knowledgeStore.ts`, `studio/src/components/AuthGate.tsx`, Knowledge Objects browser component, and corresponding `okc/server/app.py` route/reader contract.
- Required outcome: reproduce, identify the actual mismatch, add a regression test proving Studio's read client retrieves the object produced by compile, and verify the UI. Do not add another store/API.
This checkpoint is historical evidence, not proof the defect remains today. Reproduce against current tree before editing.

## Handoff format
Agent ID/task/mode; start/end SHA; files inspected/changed; findings classified; exact commands, environment and counts; commit SHA(s); remaining blocker and one next action; files other agent must avoid until handoff.

## Stop conditions
Stop if active priority/spec is ambiguous, required ADR is missing or contradictory, another agent changed the same scope, proposed change alters canonical IR/security/provenance/persistence ownership/locked architecture, or required verification environment is unavailable.

**Principle:** parallelize inspection; serialize conflicting writes; preserve one evidence-backed project state.
