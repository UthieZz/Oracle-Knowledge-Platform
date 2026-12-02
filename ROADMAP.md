# OKP Roadmap — Knowledge Infrastructure, Connect Reliability, and B2B Pilot

**Updated:** 2026-12-02
**Basis:** Current-main source, `docs/agent/P2_EXECUTION.md`, `docs/AGENT_COMMIT_LOG.md`, and targeted verification evidence.
Implementation, recorded test evidence, runtime verification and planned work are intentionally distinguished.

## Recent verified advances (2026-12-01)
- Studio local read routes: implemented `/api/dashboard`, `/api/knowledge-objects`, `/api/search` in `okc/server/app.py` reusing `SQLiteKnowledgeReader`. The implementation commit records 7 read-route tests and 19 combined read-route/P2-workflow/API-contract tests. The HTTP suite covers missing scope/query and cross-tenant filtering; malformed search bodies and same-tenant/different-silo isolation remain untested.
- Studio typecheck/build: added `studio/src/vite-env.d.ts` so `import.meta.env` is typed. `cd studio && npm run build` (tsc && vite build) exits 0. No production code or contract change.
- P2 e2e reconfirmed: `tests/test_p2_e2e_workflow.py` 4 passed. AuthGate/Firebase rules emulator still blocked (JDK 21 required; agent env has OpenJDK 17; package install restricted).

## Recent verified advances (2026-11-30)
- Full Python suite: 271 passed, 4 failed (all in `tests/test_grounded_ask.py`; GEMINI_API_KEY missing on legacy ChatService). P2 path unaffected.
- Studio/API response shapes locked by `tests/test_p2_studio_api_contract.py` (8 passed). Upload crash fixed.

## P2 workflow evidence (2026-11-29; scope clarified 2026-12-02)
- `tests/test_p2_e2e_workflow.py` has a recorded result of 4 passed, but it exercises SQLite export/SQLiteKnowledgeReader queries separately from in-memory KnowledgePackageRetriever → ContextGateway retrieval. It does not prove a persisted SQLiteReader-to-ContextGateway chain. EvidenceSpan IDs reach gateway items from the in-memory package; the timestamp assertion checks only non-empty presence, not source-mtime continuity.

## Recent verified advances (2026-11-27 and earlier)
- Local pilot verification: `scripts/verify_local_pilot.py` locks restart + source-update convergence. Script exits 0.
- Surface alignment: deprecation warning on legacy `run.py compiler` locked by regression.
- Multiple Connect reliability advances (journal quarantine, concurrent mutation, incremental sync, etc.) recorded in prior logs.

## Active priorities

### P2 — Architecture Reconciliation and Full-Workflow Verification
**Status:** IN PROGRESS. Runtime ownership is documented. Studio local read routes are implemented and have recorded HTTP-test evidence. SQLite export/reader queries and in-memory package-to-ContextGateway retrieval are tested separately; the persisted SQLite-to-gateway chain is not proven. EvidenceSpan IDs reach gateway items from the in-memory package, but source-mtime continuity is not proven.
**Gaps:** ImportPage defaults to `tenant_default/silo_default`, while LocalApiStore defaults to `default/default` unless matching environment variables are set. The read-route suite does not cover malformed/non-object search JSON or same-tenant/different-silo isolation. Local AuthGate bypass and caller-supplied scope remain single-user local-pilot behavior, not business authorization. Firebase rules emulator execution remains blocked by the recorded JDK 21 requirement.
**Next:** Align the Studio ingest/read scope configuration; add malformed-search and same-tenant/different-silo HTTP tests; settle the timestamp contract and either evidence the persisted SQLite-to-gateway path or narrow the acceptance claim; run the Firebase rules suite under JDK 21+; maintain the ownership map and checkpoint.
**Acceptance:** See `docs/agent/P2_EXECUTION.md`. P2 is 100% only when all listed criteria have reproducible evidence.

### P1 — (subsequent after P2)
Ownership and verification gates remain sequential. Do not start until P2 acceptance criteria are met.

### P3 — Local pilot operability
**Status:** Strong progress. Config files, recovery CLI, health recovery_hints, cursor/snapshot visibility, operator guide.
**Next:** diagnostics under optional deps or further one-command packaging refinements after P2.

### P4 — Business integration
**Status:** Planned. Local-folder is the proven path.
**Next:** select one valuable, feasible, secure integration after prior gates.

### P5 — B2B validation
**Status:** Not ready. Identity, access, onboarding, tenant admin, deployment, operations, and measurable pilot outcomes required.
**Acceptance:** defined readiness evidence (not architecture claims or unit tests alone).

## Constraints
- Firebase Spark / no-cost. No unapproved paid services.
- KnowledgePackage sole canonical IR for Connect path (`okc.models`).
- Preserve pipeline: IMPORT → NORMALIZE → PROCESS → ENRICH → VALIDATE → COMPILE → PACKAGE.
- Small, reversible, tested changes. Protect unrelated work.
- Do not claim B2B readiness without evidence.
- Dual `src/` / `okc/` surfaces intentional until migration evidence exists.
