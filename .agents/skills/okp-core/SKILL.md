# OKP Core Agent Skill

## Mission
OKP is local-first knowledge infrastructure. It compiles fragmented sources into reusable, structured, searchable and traceable knowledge. The knowledge layer—not chat volume or UI feature count—is the product.

## Canonical architecture
```text
Source folder → Connector → SyncEvent / SyncEngine → KnowledgeAccumulator
→ okc.models.knowledge_package.KnowledgePackage
→ processing / validation → SQLiteExporter → SQLiteKnowledgeReader
→ Retriever / ContextGateway → Studio local API → Oracle Studio
```
- `okc/` owns Connect, local API and canonical Connect IR.
- `okc.models.knowledge_package.KnowledgePackage` is the sole canonical IR for this path.
- `src/` remains a distinct legacy compiler/desktop UI/Gemini importer surface. Do not merge/delete without consumer evidence, migration plan and regressions.
- `studio/` consumes knowledge; it does not compile it.
- SQLite is the default local-pilot store. Firestore remains an explicit Studio alternative, not a canonical model or mandatory dual-write.
- Connectors emit events; KnowledgeAccumulator applies them.
Follow `docs/architecture/ADR-0001-studio-local-sqlite-boundary.md`.

## Active priority
**P2 — Architecture Reconciliation and Full-Workflow Verification.** Latest recorded blocker (2026-12-06): upload + compile persisted KnowledgeObject rows to SQLite, but Studio's Knowledge Objects view returned an empty result. Reproduce and trace the real frontend read path before changing architecture. Authority: `docs/agent/P2_EXECUTION.md`. Do not start P1/P3/P4/P5 implementation before P2 acceptance, except work needed to unblock P2.

## Mandatory session workflow
1. Read `GEMINI.md`, daily prompt, autonomous directive, `docs/agent/AGENT_COORDINATION.md`, roadmap and active priority doc.
2. Inspect git status, current remote head and recent commits; preserve unrelated work.
3. Confirm one task and bounded write scope.
4. Inspect actual implementation and tests at the relevant boundary.
5. Make the smallest reversible change.
6. Run focused tests first; broaden only when justified.
7. Record exact commands, results, environment limitations and commit SHA.
8. Update authoritative checkpoint docs only when evidence changes.
9. Report exact next action and stop.

## Invariants
- One canonical Connect IR: `okc.models.knowledge_package.KnowledgePackage`.
- Preserve source identity, provenance, chronology, EvidenceSpan continuity and tenant/silo metadata.
- Tenant/silo filters are not proof of authenticated authorization.
- Local AuthGate bypass and client/environment scope are single-user local-pilot behavior only.
- Keep connector, accumulator, compiler, exporter, reader, API and UI responsibilities separate.
- Do not add another database, reader, API service or parallel compiler to solve a defect in an existing boundary.
- Prefer deterministic processing; AI cannot replace evidence or provenance.
- No speculative rewrite, premature consolidation or unapproved paid infrastructure.

## Evidence integrity
Repository code is implementation evidence; tests prove only their assertions; deployed claims require deployed verification. Implemented ≠ Tested ≠ Integration verified ≠ Deployed. Never claim tests not run, never mark a priority complete without its acceptance evidence, never overwrite working files with placeholders, and treat historical reports/AI plans as context rather than current truth. State unknowns and the exact evidence needed.

## Two-agent coordination
OKP2 and OKP3 are independent agents. The task assignment names one owner and bounded scope; the other may audit read-only but must not concurrently edit the same files. Do not infer fixed roles from agent names. Follow `docs/agent/AGENT_COORDINATION.md`.

## End-of-run report
Agent ID/task; start/end SHA; work completed/files changed; exact commands and pass/fail/skip counts; new vs unchanged findings; blocker and exact next action; confirmation that unrelated work and architecture were preserved.
