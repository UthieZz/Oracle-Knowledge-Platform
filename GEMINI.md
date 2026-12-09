# Oracle Knowledge Platform — Agent Context

**Reconciled:** 2026-12-09 | **Implementation/runtime baseline inspected:** `52fe25476dc7f371383111c53491446f64726bff` (2026-12-05) | **Docs-only synchronization merged:** `d9bd6039f34ce78df8976d64bd67b2011e32c85e` (2026-12-09)

## Mission
OKP is local-first knowledge infrastructure. It transforms fragmented source material into reusable, structured, searchable and traceable knowledge. It is not primarily a chatbot or conversation archive.

## Current architecture
```text
Local source folder → Connector → SyncEvent / SyncEngine
→ KnowledgeAccumulator → okc.models.knowledge_package.KnowledgePackage
→ processing / validation → SQLiteExporter → SQLiteKnowledgeReader
→ Retriever / ContextGateway → Studio local API → Oracle Studio
```
- `okc/` owns Connect, the local OKC API and canonical Connect IR.
- `okc.models.knowledge_package.KnowledgePackage` is the sole canonical IR for the Connect path.
- `src/` remains the legacy compiler/desktop UI and Gemini-importer surface. Its separate KnowledgePackage is legacy, not a second canonical IR.
- `studio/` consumes knowledge; it does not compile it.
- SQLite is the default local-pilot persistence/read path. Firestore remains an explicit Studio alternative, not the canonical IR or mandatory dual-write target.
- Connectors emit events; KnowledgeAccumulator processes them. Connectors must not mutate the package directly.
- Do not merge `src/` and `okc/` without consumer evidence, migration plan and regression coverage. Follow ADR-0001.

## Current checkpoint
**P2 — Architecture Reconciliation and Full-Workflow Verification is ACTIVE.**

Latest implementation commit inspected: 2026-12-05 (`52fe254`). The documentation-only agent synchronization was subsequently merged to main as `d9bd603` on 2026-12-09. Latest recorded local runtime evidence: 2026-12-06.

Recorded evidence: Connect source-to-package and SQLite persistence/retrieval; EvidenceSpan/source timestamp continuity and tested tenant/silo filtering; Studio local read routes and API response contracts; AuthGate/Firestore rules emulator 5 passed under Temurin JDK 21.0.5 (2026-12-05); targeted P2 tests 19 passed (2026-12-05); Windows offline Python suite 278 passed (2026-12-06), excluding `tests/test_grounded_ask.py` because it requires `GEMINI_API_KEY`.

**Open P2 blocker:** On 2026-12-06, local upload + compile returned HTTP 200 and persisted KnowledgeObject rows in `okp_local.db` under `tenant_default/silo_default`, but Studio's Knowledge Objects view remained empty. Reproduce and trace the frontend read path and mode/scope alignment. See `docs/agent/P2_EXECUTION.md`. The 278-test run is not a complete full-suite pass. Do not claim the UI defect is fixed until a regression test proves Studio retrieves the compiled object.

## Priority sequence
P0 maintain-only → **P2 ACTIVE** → P1 security/provenance/authorization → P3 local-pilot operability → P4 one business integration → P5 B2B readiness evidence. Work only the next incomplete acceptance item in the active priority. P2 is not complete.

## Source-of-truth hierarchy
1. Current working tree and remote repository: implementation.
2. Reproducible tests and observed runtime: execution evidence.
3. Deployed environment: deployment/runtime claims.
4. Current ADRs and priority execution docs: accepted decisions and gates.
5. Agent context/skills: operating rules.
6. Historical chats, uploads and older audits: context only.
A prior agent summary is not evidence. Reconcile dates and scopes; newer evidence supersedes stale notes only when its source is clear.

## Required reading every run
`GEMINI.md`; `.agents/skills/okp-core/SKILL.md`; `docs/DAILY_AGENT_PROMPT.md`; `docs/agent/AUTONOMOUS_OPERATING_DIRECTIVE.md`; `docs/agent/AGENT_COORDINATION.md`; `ROADMAP.md`; `docs/agent/P2_EXECUTION.md`; `docs/architecture/ADR-0001-studio-local-sqlite-boundary.md`; `docs/IMPLEMENTATION_OWNERSHIP.md`; `docs/P2_RUNTIME_ENTRYPOINTS.md`; `docs/AGENT_COMMIT_LOG.md`; then inspect git status, remote head, recent commits and only relevant code/tests.

## Engineering rules
- Preserve provenance, chronology, source identity, EvidenceSpan continuity and tenant/silo metadata.
- Prefer deterministic processing. AI enriches knowledge; it does not replace traceability.
- Keep import, normalize, process, enrich, validate, compile and package responsibilities separate.
- Keep orchestration thin; do not put compiler logic in Studio or orchestration.
- Make the smallest reversible change satisfying a documented acceptance criterion.
- Inspect current code before editing. Never implement from a stale audit alone.
- Never overwrite non-empty source/docs with placeholders or stubs.
- Do not invent endpoints, schemas, test results or security guarantees.
- Distinguish Implemented, Tested, Integration verified and Deployed.
- Record exact commands, environment, pass/fail/skip counts and commit SHA.
- Do not repeat expensive tests or discovery without a reason.
- Do not claim B2B readiness or deployed multi-tenant authorization from local tests.
- No paid infrastructure or billing-plan change without explicit owner approval.

## Agent coordination
OKP2 and OKP3 are independent agents. Neither agent's summary is authoritative without repository evidence. Follow `docs/agent/AGENT_COORDINATION.md` for task ownership, overlap prevention, audit freshness and handoff. Agent names do not imply fixed roles; the scheduler must specify task and write scope.

**Observe → establish evidence → make the smallest correct change → verify → record → hand off.**
