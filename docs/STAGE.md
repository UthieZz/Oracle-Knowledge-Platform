# OKP Stage — Reconciled 2026-12-09

**Basis:** Implementation/runtime baseline inspected at `52fe25476dc7f371383111c53491446f64726bff` (2026-12-05), with latest recorded local runtime evidence dated 2026-12-06. Documentation-only agent sync subsequently merged to main as `d9bd6039f34ce78df8976d64bd67b2011e32c85e` (2026-12-09). This is a documentation reconciliation, not a fresh runtime test.

## Current stage

**P2 — Architecture Reconciliation and Full-Workflow Verification: IN PROGRESS.**

The local Connect workflow, KnowledgePackage persistence/retrieval boundaries, Studio API route contracts and AuthGate rules-emulator behavior have recorded passing evidence. However, a live local upload + compile persisted a KnowledgeObject to SQLite while Studio's Knowledge Objects view still displayed an empty result. This prevents P2 closure.

## Current architecture
```text
Local source folder → Connector → SyncEvent / SyncEngine
→ KnowledgeAccumulator → okc.models.knowledge_package.KnowledgePackage
→ processing / validation → SQLiteExporter → SQLiteKnowledgeReader
→ Retriever / ContextGateway → Local OKC API → Oracle Studio
```
- `okc/` owns Connect, the local API and canonical Connect IR.
- `okc.models.knowledge_package.KnowledgePackage` is the sole canonical IR for this path.
- `src/` remains the legacy compiler/desktop UI/Gemini importer surface until a separately evidenced migration is approved.
- Studio defaults to the local API and retains Firestore as an explicit alternative through `VITE_OKP_DATA_MODE=firestore`.
- SQLite and Firestore are persistence/delivery boundaries, not competing knowledge models.
- Local AuthGate bypass and client/environment-provided tenant/silo scope are single-user local-pilot behavior only.

See `docs/IMPLEMENTATION_OWNERSHIP.md` and ADR-0001.

## Recorded verification evidence

| Area | Recorded evidence | Boundary |
|---|---|---|
| Connect → KnowledgePackage → SQLite → retrieval / ContextGateway | P2 end-to-end tests passed; source identity, EvidenceSpan continuity and tested tenant/silo filtering covered | Does not prove deployed authorization |
| Studio API contracts | 8 tests passed for upload/status/compile response shapes | Does not prove browser UI renders compiled objects |
| Studio local read routes | 7 route tests passed | Does not prove Studio client selects expected mode/scope or consumes the result |
| Targeted P2 regression | 19 tests passed on 2026-12-05 | Recorded run, not rerun on 2026-12-09 |
| AuthGate / Firestore rules emulator | 5 passed under Temurin JDK 21.0.5 on 2026-12-05 | Deployed authorization remains unverified |
| Windows offline Python suite | 278 passed on 2026-12-06, excluding `tests/test_grounded_ask.py` because `GEMINI_API_KEY` was unavailable | Not a complete full-suite pass |
| Local upload + compile | HTTP 200; KnowledgeObject row persisted in `okp_local.db` under `tenant_default/silo_default` | Studio Knowledge Objects view still returned empty |

## Active P2 blocker and next action

Reproduce the 2026-12-06 visibility defect against the current tree. Trace `studio/src/services/localApiStore.ts`, `studio/src/services/knowledgeStore.ts`, `studio/src/components/AuthGate.tsx`, the Knowledge Objects browser component, the matching `okc/server/app.py` routes, `SQLiteKnowledgeReader` and the configured SQLite path.

Determine whether the mismatch is data-mode selection, tenant/silo scope, query parameters, response mapping or UI filtering. Do not guess. Add a regression test proving the Studio read client retrieves the object produced by upload + compile, then verify the browser/UI path. Make only the smallest demonstrated correction.

## Remaining boundaries

- Local pilot scope values are not trusted business identity.
- Deployed multi-tenant authorization remains unverified.
- B2B readiness is not established by local tests, emulator tests or a green build.
- Do not merge `src/` and `okc/` without consumer evidence, a migration plan and regression coverage.
- P2 remains IN PROGRESS until every acceptance criterion in `docs/agent/P2_EXECUTION.md` has reproducible evidence.

**Authority:** `docs/agent/P2_EXECUTION.md` defines P2 acceptance. `ROADMAP.md` defines priority sequence. Current code and new reproducible evidence supersede this snapshot.
